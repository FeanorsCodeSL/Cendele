import argparse
import gzip
import hashlib
import io
import json
import os
import re
import sys
import tarfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_RE = re.compile(
    r"^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*))?$"
)
STABLE_TAG_RE = re.compile(r"^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
ARCH_RE = re.compile(r"^[a-z0-9]+$")
HUB_IMAGE_LATEST = "ghcr.io/feanorscodesl/cendele-hub:latest"
HUB_IMAGE_REPO = "ghcr.io/feanorscodesl/cendele-hub"
STOCK_EXEC_START = "ExecStart=/usr/local/bin/cendele agent run"
DEB_EXEC_START = "ExecStart=/usr/bin/cendele agent run"


@dataclass(frozen=True)
class SemVer:
    major: int
    minor: int
    patch: int
    prerelease: str | None

    @property
    def core(self) -> tuple[int, int, int]:
        return (self.major, self.minor, self.patch)

    @property
    def plain(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        return f"{base}-{self.prerelease}" if self.prerelease is not None else base

    @property
    def tag(self) -> str:
        return f"v{self.plain}"

    @property
    def minor_tag(self) -> str:
        return f"v{self.major}.{self.minor}"

    @property
    def deb_version(self) -> str:
        return self.plain.replace("-", "~")

    @property
    def is_prerelease(self) -> bool:
        return self.prerelease is not None


def parse_version(raw: str) -> SemVer:
    match = VERSION_RE.fullmatch(raw.strip())
    if not match:
        raise ValueError(f"Invalid semantic version: {raw}")
    return SemVer(
        major=int(match[1]),
        minor=int(match[2]),
        patch=int(match[3]),
        prerelease=match[4],
    )


def select_aliases(version: SemVer, tags: list[str]) -> dict[str, object]:
    stable_cores: list[tuple[int, int, int]] = []
    for line in tags:
        match = STABLE_TAG_RE.fullmatch(line.strip())
        if match:
            stable_cores.append((int(match[1]), int(match[2]), int(match[3])))
    if version.is_prerelease:
        promote_latest = False
        promote_minor = False
    else:
        promote_latest = all(version.core >= other for other in stable_cores)
        same_series = [other for other in stable_cores if other[:2] == (version.major, version.minor)]
        promote_minor = all(version.core >= other for other in same_series)
    aliases: list[str] = []
    if promote_minor:
        aliases.append(version.minor_tag)
    if promote_latest:
        aliases.append("latest")
    return {
        "aliases": aliases,
        "deb_version": version.deb_version,
        "minor_tag": version.minor_tag,
        "prerelease": version.is_prerelease,
        "promote_latest": promote_latest,
        "promote_minor": promote_minor,
        "tag": version.tag,
        "version": version.plain,
    }


def read_text_lf(path: Path) -> bytes:
    if not path.is_file():
        raise FileNotFoundError(f"Missing required input file: {path}")
    text = path.read_bytes().decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def read_binary(path: Path) -> bytes:
    if not path.is_file():
        raise FileNotFoundError(f"Missing required input file: {path}")
    return path.read_bytes()


def collect_directories(file_paths: list[str], include_dot_root: bool) -> list[str]:
    dirs: set[str] = set()
    if include_dot_root:
        dirs.add("./")
    for raw_path in file_paths:
        parts = raw_path.split("/")
        for depth in range(1, len(parts)):
            prefix = "/".join(parts[:depth])
            if prefix:
                dirs.add(f"{prefix}/")
    return sorted(dirs, key=lambda item: tuple(item.rstrip("/").split("/")))


def sort_key(path: str, is_dir: bool) -> tuple[tuple[str, ...], int]:
    return (tuple(path.rstrip("/").split("/")), 0 if is_dir else 1)


def build_tar_gz(entries: list[tuple[str, bytes, int]], include_dot_root: bool = False) -> bytes:
    directories = collect_directories([path for path, _, _ in entries], include_dot_root)
    ordered: list[tuple[str, bytes | None, int]] = [(directory, None, 0o755) for directory in directories]
    ordered.extend((path, payload, mode) for path, payload, mode in entries)
    ordered.sort(key=lambda item: sort_key(item[0], item[1] is None))
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=9, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as archive:
            for path, payload, mode in ordered:
                info = tarfile.TarInfo(name=path)
                info.uid = 0
                info.gid = 0
                info.uname = "root"
                info.gname = "root"
                info.mtime = 0
                info.mode = mode
                if payload is None:
                    info.type = tarfile.DIRTYPE
                    info.size = 0
                    archive.addfile(info)
                else:
                    info.type = tarfile.REGTYPE
                    info.size = len(payload)
                    archive.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


def build_ar(members: list[tuple[str, bytes]]) -> bytes:
    chunks = [b"!<arch>\n"]
    for name, payload in members:
        name_bytes = name.encode("ascii")
        if len(name_bytes) > 16:
            raise ValueError(f"ar member name exceeds 16 bytes: {name}")
        size_bytes = str(len(payload)).encode("ascii")
        if len(size_bytes) > 10:
            raise ValueError(f"ar member size exceeds 10 digits: {name}")
        header = (
            name_bytes.ljust(16, b" ")
            + b"0".ljust(12, b" ")
            + b"0".ljust(6, b" ")
            + b"0".ljust(6, b" ")
            + b"100644".ljust(8, b" ")
            + size_bytes.ljust(10, b" ")
            + b"`\n"
        )
        chunks.append(header)
        chunks.append(payload)
        if len(payload) % 2 == 1:
            chunks.append(b"\n")
    return b"".join(chunks)


def render_control(deb_version: str, arch: str, installed_size_kib: int) -> bytes:
    lines = [
        "Package: cendele-agent",
        f"Version: {deb_version}",
        f"Architecture: {arch}",
        "Maintainer: Cendelë Contributors <noreply@github.com>",
        "Section: admin",
        "Priority: optional",
        f"Installed-Size: {max(installed_size_kib, 1)}",
        "Depends: libssl3t64 | libssl3, systemd",
        "Homepage: https://github.com/FeanorsCodeSL/Cendele",
        "Description: Cendelë DGX Spark monitoring agent",
        " Lightweight telemetry agent for NVIDIA DGX Spark nodes that reports",
        " host memory and GPU driver telemetry to a paired Cendelë Hub over",
        " mutually authenticated TLS.",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def render_md5sums(data_entries: list[tuple[str, bytes, int]]) -> bytes:
    rows: list[tuple[str, str]] = []
    for path, payload, _ in data_entries:
        relative = path[2:] if path.startswith("./") else path.lstrip("/")
        digest = hashlib.md5(payload).hexdigest()
        rows.append((relative, digest))
    rows.sort(key=lambda item: item[0])
    return "".join(f"{digest}  {relative}\n" for relative, digest in rows).encode("utf-8")


def render_postinst(stock_service_sha256: str) -> bytes:
    script = """#!/bin/sh
set -eu

systemd_running() {
    command -v systemctl >/dev/null 2>&1 && { [ -d /run/systemd/system ] || [ "${CENDELE_SYSTEMCTL_TEST:-0}" = "1" ]; }
}

is_valid_cendele_account() {
    passwd_entry="$(getent passwd cendele 2>/dev/null || true)"
    [ -n "$passwd_entry" ] || return 1
    uid="$(id -u cendele 2>/dev/null || true)"
    case "$uid" in
        ""|0|*[!0-9]*) return 1 ;;
    esac
    [ "$(id -Gn cendele 2>/dev/null || true)" = "cendele" ] || return 1
    [ "$(printf '%s\\n' "$passwd_entry" | cut -d: -f6-)" = "/var/lib/cendele:/usr/sbin/nologin" ] || return 1
}

case "${1:-}" in
    configure)
        if [ -L /var/lib/cendele ] || [ -L /etc/cendele ] || [ -L /var/lib/cendele-install ]; then
            echo "Refusing to configure Cendelë with symlinked state, config, or install metadata directory." >&2
            exit 1
        fi
        if [ -e /var/lib/cendele ] && [ ! -d /var/lib/cendele ]; then
            echo "Refusing to configure Cendelë: /var/lib/cendele is not a directory." >&2
            exit 1
        fi
        if [ -e /etc/cendele ] && [ ! -d /etc/cendele ]; then
            echo "Refusing to configure Cendelë: /etc/cendele is not a directory." >&2
            exit 1
        fi
        if [ -e /var/lib/cendele-install ] && [ ! -d /var/lib/cendele-install ]; then
            echo "Refusing to configure Cendelë: /var/lib/cendele-install is not a directory." >&2
            exit 1
        fi

        created_account=0
        if ! getent passwd cendele >/dev/null 2>&1; then
            useradd --system --user-group --home-dir /var/lib/cendele --no-create-home --shell /usr/sbin/nologin cendele
            created_account=1
        fi
        if ! is_valid_cendele_account; then
            echo "The existing cendele account must be a dedicated unprivileged service account." >&2
            exit 1
        fi

        install -d -m 0700 -o root -g root /var/lib/cendele-install
        if [ "$created_account" = "1" ]; then
            if [ -L /var/lib/cendele-install/created-account ] || [ -d /var/lib/cendele-install/created-account ]; then
                echo "Refusing to overwrite unexpected managed-account marker path." >&2
                exit 1
            fi
            install -m 0600 -o root -g root /dev/null /var/lib/cendele-install/created-account
        fi
        install -d -m 0700 -o cendele -g cendele /var/lib/cendele
        install -d -m 0755 -o root -g root /etc/cendele
        if [ -L /var/lib/cendele-install/configured ] || [ -d /var/lib/cendele-install/configured ]; then
            echo "Refusing to overwrite unexpected install metadata marker path." >&2
            exit 1
        fi
        install -m 0600 -o root -g root /dev/null /var/lib/cendele-install/configured

        stock_unit_sha256="__STOCK_UNIT_SHA256__"
        legacy_unit="/etc/systemd/system/cendele-agent.service"
        legacy_wants="/etc/systemd/system/multi-user.target.wants/cendele-agent.service"
        legacy_bin="/usr/local/bin/cendele"
        migrated_legacy=0
        was_enabled=0
        was_active=0

        if systemd_running; then
            if systemctl is-enabled --quiet cendele-agent.service 2>/dev/null; then
                was_enabled=1
            fi
            if systemctl is-active --quiet cendele-agent.service 2>/dev/null; then
                was_active=1
            fi
        fi

        if [ -L "$legacy_unit" ]; then
            echo "Warning: /etc/systemd/system/cendele-agent.service is customized; leaving it and /usr/local/bin/cendele untouched." >&2
        elif [ -f "$legacy_unit" ]; then
            actual_sha256="$(sha256sum "$legacy_unit" | cut -d' ' -f1)"
            if [ "$actual_sha256" = "$stock_unit_sha256" ]; then
                rm -f -- "$legacy_unit"
                if [ -L "$legacy_wants" ]; then
                    rm -f -- "$legacy_wants"
                fi
                if [ -f "$legacy_bin" ] && [ ! -L "$legacy_bin" ]; then
                    rm -f -- "$legacy_bin"
                fi
                migrated_legacy=1
            else
                echo "Warning: /etc/systemd/system/cendele-agent.service differs from the stock unit; leaving it and /usr/local/bin/cendele untouched." >&2
            fi
        elif [ -e "$legacy_unit" ]; then
            echo "Warning: /etc/systemd/system/cendele-agent.service is customized; leaving it and /usr/local/bin/cendele untouched." >&2
        fi

        if systemd_running; then
            systemctl daemon-reload
            if [ "$migrated_legacy" = "1" ] && [ "$was_enabled" = "1" ]; then
                systemctl reenable cendele-agent.service
            fi
            if [ "$was_active" = "1" ]; then
                systemctl restart cendele-agent.service
            fi
        fi
        ;;
esac
"""
    return script.replace("__STOCK_UNIT_SHA256__", stock_service_sha256).encode("utf-8")


def render_prerm() -> bytes:
    script = """#!/bin/sh
set -eu

systemd_running() {
    command -v systemctl >/dev/null 2>&1 && { [ -d /run/systemd/system ] || [ "${CENDELE_SYSTEMCTL_TEST:-0}" = "1" ]; }
}

case "${1:-}" in
    remove)
        if systemd_running && [ ! -e /etc/systemd/system/cendele-agent.service ] && [ ! -L /etc/systemd/system/cendele-agent.service ]; then
            systemctl disable --now cendele-agent.service || true
        fi
        ;;
esac
"""
    return script.encode("utf-8")


def render_postrm() -> bytes:
    script = """#!/bin/sh
set -eu

systemd_running() {
    command -v systemctl >/dev/null 2>&1 && { [ -d /run/systemd/system ] || [ "${CENDELE_SYSTEMCTL_TEST:-0}" = "1" ]; }
}

is_valid_cendele_account() {
    passwd_entry="$(getent passwd cendele 2>/dev/null || true)"
    [ -n "$passwd_entry" ] || return 1
    uid="$(id -u cendele 2>/dev/null || true)"
    case "$uid" in
        ""|0|*[!0-9]*) return 1 ;;
    esac
    [ "$(id -Gn cendele 2>/dev/null || true)" = "cendele" ] || return 1
    [ "$(printf '%s\\n' "$passwd_entry" | cut -d: -f6-)" = "/var/lib/cendele:/usr/sbin/nologin" ] || return 1
}

is_root_marker() {
    [ ! -L /var/lib/cendele-install ] && [ -d /var/lib/cendele-install ] &&
    [ "$(stat -c '%u' /var/lib/cendele-install 2>/dev/null || true)" = "0" ] &&
    [ ! -L "$1" ] && [ -f "$1" ] && [ "$(stat -c '%u' "$1" 2>/dev/null || true)" = "0" ]
}

case "${1:-}" in
    remove)
        if systemd_running; then
            systemctl daemon-reload
        fi
        ;;
    purge)
        if [ -L /var/lib/cendele-install ]; then
            echo "Refusing to purge with symlinked install metadata directory." >&2
            exit 1
        fi
        delete_state=0
        if is_root_marker /var/lib/cendele-install/configured; then
            if [ -L /var/lib/cendele ] || [ -L /etc/cendele ]; then
                echo "Refusing to purge symlinked state or config directory." >&2
                exit 1
            fi
            delete_state=1
        fi
        delete_account=0
        if is_root_marker /var/lib/cendele-install/created-account; then
            if is_valid_cendele_account; then
                delete_account=1
            fi
        fi
        if [ "$delete_state" = "1" ]; then
            if [ -d /var/lib/cendele ] && [ ! -L /var/lib/cendele ]; then
                rm -rf -- /var/lib/cendele
            fi
            if [ -d /etc/cendele ] && [ ! -L /etc/cendele ]; then
                rm -rf -- /etc/cendele
            fi
        fi
        if [ "$delete_account" = "1" ]; then
            userdel cendele || true
            if getent group cendele >/dev/null 2>&1; then
                groupdel cendele || true
            fi
        fi
        removed_marker=0
        if is_root_marker /var/lib/cendele-install/configured; then
            rm -f -- /var/lib/cendele-install/configured
            removed_marker=1
        fi
        if is_root_marker /var/lib/cendele-install/created-account; then
            rm -f -- /var/lib/cendele-install/created-account
            removed_marker=1
        fi
        if [ "$removed_marker" = "1" ] && [ ! -L /var/lib/cendele-install ] && [ -d /var/lib/cendele-install ] && [ "$(stat -c '%u' /var/lib/cendele-install 2>/dev/null || true)" = "0" ]; then
            rmdir -- /var/lib/cendele-install 2>/dev/null || true
        fi
        if systemd_running; then
            systemctl daemon-reload
        fi
        ;;
    upgrade|failed-upgrade|abort-install|abort-upgrade|disappear)
        if systemd_running; then
            systemctl daemon-reload
        fi
        ;;
esac
"""
    return script.encode("utf-8")


def build_agent_deb(
    version: SemVer,
    agent_arch: str,
    agent_binary: bytes,
    stock_service_bytes: bytes,
    license_bytes: bytes,
    curl_copying: bytes,
    curl_version: bytes,
    nvidia_copying: bytes,
) -> bytes:
    stock_service_sha256 = hashlib.sha256(stock_service_bytes).hexdigest()
    stock_service_text = stock_service_bytes.decode("utf-8")
    if stock_service_text.count(STOCK_EXEC_START) != 1:
        raise ValueError(f"Expected exactly one '{STOCK_EXEC_START}' line in agent service unit")
    deb_service_bytes = stock_service_text.replace(STOCK_EXEC_START, DEB_EXEC_START, 1).encode("utf-8")
    data_entries = [
        ("./usr/bin/cendele", agent_binary, 0o755),
        ("./lib/systemd/system/cendele-agent.service", deb_service_bytes, 0o644),
        ("./usr/share/doc/cendele-agent/copyright", license_bytes, 0o644),
        ("./usr/share/doc/cendele-agent/curl-COPYING", curl_copying, 0o644),
        ("./usr/share/doc/cendele-agent/curl-version", curl_version, 0o644),
        ("./usr/share/doc/cendele-agent/nvidia-COPYING", nvidia_copying, 0o644),
    ]
    installed_size_kib = sum((len(payload) + 1023) // 1024 for _, payload, _ in data_entries)
    control_entries = [
        ("./control", render_control(version.deb_version, agent_arch, installed_size_kib), 0o644),
        ("./md5sums", render_md5sums(data_entries), 0o644),
        ("./postinst", render_postinst(stock_service_sha256), 0o755),
        ("./prerm", render_prerm(), 0o755),
        ("./postrm", render_postrm(), 0o755),
    ]
    control_tar_gz = build_tar_gz(control_entries, include_dot_root=True)
    data_tar_gz = build_tar_gz(data_entries, include_dot_root=True)
    return build_ar([
        ("debian-binary", b"2.0\n"),
        ("control.tar.gz", control_tar_gz),
        ("data.tar.gz", data_tar_gz),
    ])


def write_output_file(path: Path, payload: bytes, executable: bool = False) -> None:
    path.write_bytes(payload)
    if os.name != "nt":
        path.chmod(0o755 if executable else 0o644)


def package_release(options: argparse.Namespace, version: SemVer) -> None:
    if not ARCH_RE.fullmatch(options.agent_arch):
        raise ValueError(f"Invalid agent architecture: {options.agent_arch}")
    agent_dir: Path = options.agent_dir
    measure_amd64_dir: Path = options.measure_amd64_dir
    measure_arm64_dir: Path = options.measure_arm64_dir
    out_dir: Path = options.out

    agent_binary = read_binary(agent_dir / "cendele")
    curl_copying = read_text_lf(agent_dir / "curl-COPYING")
    curl_version = read_text_lf(agent_dir / "curl-version")
    nvidia_copying = read_text_lf(agent_dir / "nvidia-COPYING")
    measure_amd64_binary = read_binary(measure_amd64_dir / "cendele")
    measure_arm64_binary = read_binary(measure_arm64_dir / "cendele")

    compose_template = read_text_lf(options.compose_template).decode("utf-8")
    if compose_template.count(HUB_IMAGE_LATEST) < 1:
        raise ValueError(f"Expected '{HUB_IMAGE_LATEST}' in {options.compose_template}")
    compose_bytes = compose_template.replace(
        HUB_IMAGE_LATEST, f"{HUB_IMAGE_REPO}:{version.tag}"
    ).encode("utf-8")

    hub_install_sh = read_text_lf(options.hub_install_sh)
    hub_install_ps1 = read_text_lf(options.hub_install_ps1)
    agent_install_sh = read_text_lf(options.agent_install_sh)
    agent_installer_sh = read_text_lf(options.agent_installer_sh)
    agent_uninstall_sh = read_text_lf(options.agent_uninstall_sh)
    stock_service_bytes = read_text_lf(options.agent_service)
    license_bytes = read_text_lf(options.license)

    deb_bytes = build_agent_deb(
        version=version,
        agent_arch=options.agent_arch,
        agent_binary=agent_binary,
        stock_service_bytes=stock_service_bytes,
        license_bytes=license_bytes,
        curl_copying=curl_copying,
        curl_version=curl_version,
        nvidia_copying=nvidia_copying,
    )

    agent_prefix = f"cendele-agent_{version.plain}_linux_{options.agent_arch}"
    agent_tarball = build_tar_gz([
        (f"{agent_prefix}/cendele", agent_binary, 0o755),
        (f"{agent_prefix}/cendele-agent.service", stock_service_bytes, 0o644),
        (f"{agent_prefix}/install.sh", agent_install_sh, 0o755),
        (f"{agent_prefix}/uninstall.sh", agent_uninstall_sh, 0o755),
        (f"{agent_prefix}/curl-COPYING", curl_copying, 0o644),
        (f"{agent_prefix}/curl-version", curl_version, 0o644),
        (f"{agent_prefix}/nvidia-COPYING", nvidia_copying, 0o644),
        (f"{agent_prefix}/LICENSE", license_bytes, 0o644),
    ])

    measure_amd64_prefix = f"cendele-measure_{version.plain}_linux_amd64"
    measure_amd64_tarball = build_tar_gz([
        (f"{measure_amd64_prefix}/cendele", measure_amd64_binary, 0o755),
        (f"{measure_amd64_prefix}/LICENSE", license_bytes, 0o644),
    ])

    measure_arm64_prefix = f"cendele-measure_{version.plain}_linux_arm64"
    measure_arm64_tarball = build_tar_gz([
        (f"{measure_arm64_prefix}/cendele", measure_arm64_binary, 0o755),
        (f"{measure_arm64_prefix}/LICENSE", license_bytes, 0o644),
    ])

    artifacts: list[tuple[str, bytes, bool]] = [
        (f"cendele-agent_{version.deb_version}_{options.agent_arch}.deb", deb_bytes, False),
        (f"{agent_prefix}.tar.gz", agent_tarball, False),
        (f"{measure_amd64_prefix}.tar.gz", measure_amd64_tarball, False),
        (f"{measure_arm64_prefix}.tar.gz", measure_arm64_tarball, False),
        ("compose.yaml", compose_bytes, False),
        ("install-hub.sh", hub_install_sh, True),
        ("install-hub.ps1", hub_install_ps1, False),
        ("install-agent.sh", agent_installer_sh, True),
    ]

    if out_dir.exists():
        if not out_dir.is_dir():
            raise ValueError(f"Output path exists and is not a directory: {out_dir}")
        if any(out_dir.iterdir()):
            raise ValueError(f"Output directory must be empty: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    checksum_lines: list[str] = []
    for filename, payload, executable in sorted(artifacts, key=lambda item: item[0]):
        write_output_file(out_dir / filename, payload, executable=executable)
        digest = hashlib.sha256(payload).hexdigest()
        checksum_lines.append(f"{digest}  {filename}\n")
    write_output_file(out_dir / "SHA256SUMS", "".join(checksum_lines).encode("utf-8"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--select-aliases", action="store_true")
    parser.add_argument("--version", required=True)
    parser.add_argument("--tags-file", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--agent-dir", type=Path)
    parser.add_argument("--agent-arch", default="arm64")
    parser.add_argument("--measure-amd64-dir", type=Path)
    parser.add_argument("--measure-arm64-dir", type=Path)
    parser.add_argument("--compose-template", type=Path, default=ROOT / "deploy" / "hub" / "compose.release.yaml")
    parser.add_argument("--hub-install-sh", type=Path, default=ROOT / "deploy" / "hub" / "install.sh")
    parser.add_argument("--hub-install-ps1", type=Path, default=ROOT / "deploy" / "hub" / "install.ps1")
    parser.add_argument("--agent-install-sh", type=Path, default=ROOT / "deploy" / "agent" / "install.sh")
    parser.add_argument("--agent-installer-sh", type=Path, default=ROOT / "deploy" / "agent" / "install-agent.sh")
    parser.add_argument("--agent-uninstall-sh", type=Path, default=ROOT / "deploy" / "agent" / "uninstall.sh")
    parser.add_argument("--agent-service", type=Path, default=ROOT / "deploy" / "agent" / "cendele-agent.service")
    parser.add_argument("--license", type=Path, default=ROOT / "LICENSE")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    options = parser.parse_args(argv)
    try:
        version = parse_version(options.version)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    if options.select_aliases:
        if options.tags_file is None:
            print("--tags-file is required with --select-aliases", file=sys.stderr)
            return 2
        if str(options.tags_file) == "-":
            raw_tags = sys.stdin.read().splitlines()
        else:
            if not options.tags_file.exists() or options.tags_file.is_dir():
                print(f"Missing tags file: {options.tags_file}", file=sys.stderr)
                return 2
            raw_tags = options.tags_file.read_text(encoding="utf-8").splitlines()
        result = select_aliases(version, raw_tags)
        sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
        return 0
    missing = [
        flag
        for flag, value in (
            ("--out", options.out),
            ("--agent-dir", options.agent_dir),
            ("--measure-amd64-dir", options.measure_amd64_dir),
            ("--measure-arm64-dir", options.measure_arm64_dir),
        )
        if value is None
    ]
    if missing:
        print(f"Missing required arguments: {', '.join(missing)}", file=sys.stderr)
        return 2
    try:
        package_release(options, version)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    except FileNotFoundError as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
