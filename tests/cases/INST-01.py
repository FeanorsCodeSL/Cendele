import hashlib
import http.server
import io
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from chromium import IMAGE as CHROMIUM_IMAGE
from hub import docker, fingerprint, installation, native_arch, wait_until

STORY = "STORY:INST-01"
ROOT = Path(__file__).resolve().parents[2]
STOCK_UNIT_SHA256 = hashlib.sha256(
    (ROOT / "deploy" / "agent" / "cendele-agent.service").read_bytes().replace(b"\r\n", b"\n")
).hexdigest()


def run_cmd(
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    stdin_text: str | None = None,
    cwd: Path | None = None,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd or ROOT,
        env=env,
        input=stdin_text,
        stdin=subprocess.DEVNULL if stdin_text is None else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def make_distinct_hub_image(base_image: str, tag: str) -> str:
    dockerfile = f'FROM {base_image}\nLABEL org.cendele.test.version="{tag}"\n'
    proc = subprocess.run(
        ["docker", "build", "-q", "-t", tag, "-"],
        input=dockerfile.encode("utf-8"),
        capture_output=True,
        check=True,
    )
    if not proc.stdout.strip():
        raise AssertionError("Failed to build distinct Hub tag")
    return docker("image", "inspect", "-f", "{{.Id}}", tag)


class ReleaseFixtureServer:
    def __init__(self, root: Path, latest_tag: str = ""):
        self.root = root
        self.latest_tag = latest_tag
        self.httpd: http.server.ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port = 0

    def __enter__(self) -> "ReleaseFixtureServer":
        root = self.root
        latest_tag = self.latest_tag

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                if latest_tag and path in ("/latest", "/releases/latest"):
                    self.send_response(302)
                    self.send_header("Location", f"/releases/tag/{latest_tag}")
                    self.end_headers()
                    return
                if latest_tag and path == f"/releases/tag/{latest_tag}":
                    self.send_response(200)
                    self.send_header("Content-Length", "2")
                    self.end_headers()
                    self.wfile.write(b"ok")
                    return
                rel = path.lstrip("/")
                if rel.startswith("releases/download/"):
                    parts = rel.split("/", 3)
                    target = root / parts[2] / parts[3] if len(parts) == 4 else root / "__missing__"
                elif rel.startswith("download/"):
                    parts = rel.split("/", 2)
                    target = root / parts[1] / parts[2] if len(parts) == 3 else root / "__missing__"
                else:
                    target = root / rel
                if not target.is_file():
                    self.send_response(404)
                    self.end_headers()
                    return
                data = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format: str, *args: object) -> None:
                return

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = int(self.httpd.server_address[1])
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
        if self.thread is not None:
            self.thread.join(timeout=5)


def run_packager(version: str, out_dir: Path, *options: str) -> subprocess.CompletedProcess[str]:
    agent_dir = os.environ["CENDELE_EXPORT_AGENT_ARM64"]
    measure_amd64 = os.environ["CENDELE_EXPORT_MEASURE_AMD64"]
    measure_arm64 = os.environ["CENDELE_EXPORT_MEASURE_ARM64"]
    return run_cmd([
        sys.executable,
        str(ROOT / "scripts" / "package.py"),
        "--version", version,
        "--out", str(out_dir),
        "--agent-dir", agent_dir,
        "--measure-amd64-dir", measure_amd64,
        "--measure-arm64-dir", measure_arm64,
        *options,
    ])


def package_release_dir(version: str, out_dir: Path) -> None:
    res = run_packager(version, out_dir)
    if res.returncode != 0:
        raise AssertionError(f"package.py failed: {res.stderr}\n{res.stdout}")


class HubInstallLifecycle(unittest.TestCase):
    def test_release_compose_and_posix_installer(self) -> None:
        for bind in ("127.0.0.1", "::1", "0.0.0.0"):
            res = run_cmd(
                ["docker", "compose", "-f", "deploy/hub/compose.release.yaml", "config"],
                env={**os.environ, "CENDELE_BIND": bind},
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertRegex(res.stdout, r"(?m)^name:\s*cendele-hub\r?$")
        missing_env = {k: v for k, v in os.environ.items() if k != "CENDELE_BIND"}
        missing = run_cmd(
            ["docker", "compose", "-f", "deploy/hub/compose.release.yaml", "config", "-q"],
            env=missing_env,
        )
        self.assertNotEqual(missing.returncode, 0)

        with installation(native_arch()) as hub:
            hub.init("localhost")
            issuer_pem = hub.issuer
            expected_fp = hub.issuer_digest()

        with tempfile.TemporaryDirectory(prefix="cendele-posix-hub-") as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "issuer.crt").write_text(issuer_pem, encoding="utf-8", newline="\n")
            shutil.copyfile(ROOT / "deploy" / "hub" / "install.sh", tmp_path / "install.sh")
            shutil.copyfile(ROOT / "deploy" / "hub" / "compose.release.yaml", tmp_path / "compose.release.yaml")
            test_script = """
import hashlib, http.server, json, os, pathlib, re, shutil, socket, subprocess, tempfile, threading

work = pathlib.Path("/work")
install_sh = work / "install.sh"
compose_tpl = work / "compose.release.yaml"
expected_fp = os.environ["EXPECTED_FP"]

assert b"\\r" not in install_sh.read_bytes()
assert subprocess.run(["/bin/sh", "-n", str(install_sh)], check=False).returncode == 0

tmp = pathlib.Path(tempfile.mkdtemp(prefix="hubsh-"))
try:
    rel_dir = tmp / "rel"
    (rel_dir / "v1.0.0").mkdir(parents=True)
    compose_bytes = compose_tpl.read_bytes().replace(
        b"ghcr.io/feanorscodesl/cendele-hub:latest",
        b"ghcr.io/feanorscodesl/cendele-hub:v1.0.0",
    )
    (rel_dir / "v1.0.0" / "compose.yaml").write_bytes(compose_bytes)
    good_sum = hashlib.sha256(compose_bytes).hexdigest()
    (rel_dir / "v1.0.0" / "SHA256SUMS").write_text(f"{good_sum}  compose.yaml\\n", encoding="utf-8")

    (rel_dir / "v0.9.9").mkdir(parents=True)
    (rel_dir / "v0.9.9" / "compose.yaml").write_bytes(compose_bytes)
    (rel_dir / "v0.9.9" / "SHA256SUMS").write_text(("0" * 64) + "  compose.yaml\\n", encoding="utf-8")

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            p = self.path.split("?", 1)[0]
            if p == "/releases/latest":
                self.send_response(302)
                self.send_header("Location", "/releases/tag/v1.0.0")
                self.end_headers()
                return
            if p == "/releases/tag/v1.0.0":
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")
                return
            if p.startswith("/broken/"):
                self.send_response(404)
                self.end_headers()
                return
            parts = p.lstrip("/").split("/")
            if len(parts) == 4 and parts[0] == "releases" and parts[1] == "download":
                target = rel_dir / parts[2] / parts[3]
            else:
                target = rel_dir / "__missing__"
            if not target.is_file():
                self.send_response(404)
                self.end_headers()
                return
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def log_message(self, *args):
            return

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    state_dir = tmp / "docker-state"
    state_dir.mkdir()
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    docker_shim = bin_dir / "docker"
    docker_shim.write_text('''#!/usr/bin/python3
import json, os, pathlib, sys
state = pathlib.Path(os.environ["MOCK_STATE"])
log_path = state / "calls.jsonl"
args = sys.argv[1:]
with log_path.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({
        "args": args,
        "COMPOSE_PROJECT_NAME": os.environ.get("COMPOSE_PROJECT_NAME"),
        "CENDELE_IMAGE": os.environ.get("CENDELE_IMAGE"),
        "CENDELE_BIND": os.environ.get("CENDELE_BIND"),
        "CENDELE_PORT": os.environ.get("CENDELE_PORT"),
    }) + chr(10))

def read_json(name, default):
    p = state / name
    return json.loads(p.read_text()) if p.is_file() else default

def write_json(name, value):
    (state / name).write_text(json.dumps(value))

if args == ["compose", "version"]:
    print("Docker Compose version v2.29.0")
    raise SystemExit(0)
if len(args) >= 4 and args[0] == "image" and args[1] == "inspect":
    ref = args[-1]
    imgs = read_json("images.json", {})
    if ref in imgs:
        print(imgs[ref])
        raise SystemExit(0)
    raise SystemExit(1)
if len(args) >= 3 and args[0] == "volume" and args[1] == "inspect":
    vol = args[-1]
    if os.environ.get("MOCK_VOL_INSPECT_ERR"):
        sys.stderr.write(os.environ["MOCK_VOL_INSPECT_ERR"] + chr(10))
        raise SystemExit(1)
    vols = read_json("volumes.json", {})
    if vol in vols:
        info = vols[vol]
        print(f"{info['project']}|{info['logical']}")
        raise SystemExit(0)
    sys.stderr.write(f"Error response from daemon: No such volume: {vol}" + chr(10))
    raise SystemExit(1)
if len(args) >= 3 and args[0] == "volume" and args[1] == "rm":
    vol = args[-1]
    vols = read_json("volumes.json", {})
    if vol in vols:
        vols.pop(vol, None)
        write_json("volumes.json", vols)
        inited = read_json("inited.json", {})
        inited.pop(vol, None)
        write_json("inited.json", inited)
        print(vol)
        raise SystemExit(0)
    sys.stderr.write(f"Error: No such volume: {vol}" + chr(10))
    raise SystemExit(1)
if len(args) >= 4 and args[0] == "inspect":
    cid = args[-1]
    containers = read_json("containers.json", {})
    if cid in containers:
        print(containers[cid])
        raise SystemExit(0)
    raise SystemExit(1)
if args and args[0] == "compose":
    project = ""
    if "-p" in args:
        project = args[args.index("-p") + 1]
    joined = " ".join(args)
    vol_name = f"{project}_state"
    if "pull" in args:
        raise SystemExit(0)
    if "printf INITIALIZED" in joined:
        inited = read_json("inited.json", {})
        sys.stdout.write("INITIALIZED" if inited.get(vol_name) else "EMPTY")
        raise SystemExit(0)
    if "hub" in args and "init" in args:
        inited = read_json("inited.json", {})
        inited[vol_name] = True
        write_json("inited.json", inited)
        vols = read_json("volumes.json", {})
        vols[vol_name] = {"project": project, "logical": "state"}
        write_json("volumes.json", vols)
        print("Hub initialized.")
        print("Issuer SHA-256: " + ("0" * 64))
        raise SystemExit(0)
    if "/data/issuer.crt" in args and "cat" in args:
        sys.stdout.buffer.write(pathlib.Path(os.environ["ISSUER_PEM"]).read_bytes())
        raise SystemExit(0)
    if "up" in args and "-d" in args:
        imgs = read_json("images.json", {})
        img_id = os.environ.get("MOCK_FORCE_CONTAINER_IMG") or imgs.get(os.environ.get("CENDELE_IMAGE", ""), "sha256:unknown")
        containers = read_json("containers.json", {})
        containers[f"cid-{project}"] = img_id
        write_json("containers.json", containers)
        raise SystemExit(0)
    if "ps" in args and "-q" in args:
        containers = read_json("containers.json", {})
        cid = f"cid-{project}"
        if cid in containers:
            print(cid)
        raise SystemExit(0)
    if "down" in args:
        assert "-v" not in args, "Purge must never pass -v to docker compose down"
        containers = read_json("containers.json", {})
        containers.pop(f"cid-{project}", None)
        write_json("containers.json", containers)
        raise SystemExit(0)
raise SystemExit(0)
''', encoding="utf-8")
    docker_shim.chmod(0o755)
    (state_dir / "images.json").write_text(json.dumps({
        "ghcr.io/feanorscodesl/cendele-hub:v1.0.0": "sha256:" + ("1" * 64),
        "ghcr.io/feanorscodesl/cendele-hub:v2.0.0": "sha256:" + ("2" * 64),
    }))
    (state_dir / "volumes.json").write_text(json.dumps({
        "cendele_state": {"project": "cendele", "logical": "state"},
        "hub-v6_reports": {"project": "hub-v6", "logical": "reports"},
    }))

    uname_shim = bin_dir / "uname"
    uname_shim.write_text('''#!/bin/sh
if [ "${1:-}" = -s ]; then printf '%s' "${MOCK_UNAME:-Linux}"; printf '\\n'; else /bin/uname "$@"; fi
''', encoding="utf-8")
    uname_shim.chmod(0o755)

    base_env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "MOCK_STATE": str(state_dir),
        "ISSUER_PEM": str(work / "issuer.crt"),
        "EXPECTED_FP": expected_fp,
        "CENDELE_IMAGE": "hostile/override:wrong",
    }

    def run_sh(argv, env=None, stdin_text="secret-passphrase-123\\n"):
        return subprocess.run(
            ["/bin/sh", str(install_sh), *argv],
            env=env or base_env,
            input=stdin_text,
            capture_output=True,
            text=True,
        )

    for bad in (
        ["install", "--name", "0.0.0.0", "--dir", str(tmp / "b1"), "--no-pull"],
        ["install", "--name", "::", "--dir", str(tmp / "b2"), "--no-pull"],
        ["install", "--name", "hub.local", "--dir", str(tmp / "b3"), "--no-pull"],
        ["install", "--name", "hub.local", "--bind", "0.0.0.0", "--dir", str(tmp / "b4"), "--no-pull"],
        ["install", "--name", "hub.local", "--bind", "::", "--dir", str(tmp / "b5"), "--no-pull"],
        ["install", "--name", "8.8.8.8", "--dir", str(tmp / "b6"), "--no-pull"],
        ["install", "--name", "hub.local", "--bind", "8.8.8.8", "--dir", str(tmp / "b7"), "--no-pull"],
    ):
        r = run_sh(bad)
        assert r.returncode == 2, f"Expected exit 2 for {bad}, got {r.returncode}: {r.stderr}"

    unres = run_sh(["install", "--name", "192.168.1.30", "--dir", str(tmp / "unres"),
                    "--release-base", f"http://127.0.0.1:{port}/broken", "--no-pull"])
    assert unres.returncode == 1 and not (tmp / "unres").exists(), "Unresolvable latest must fail closed"

    unmarked_conflict = tmp / "existing-unmarked"
    unmarked_conflict.mkdir()
    (unmarked_conflict / ".env").write_text("USER_SECRET=keep\\n")
    (unmarked_conflict / "compose.yaml").write_text("services: {}\\n")
    conflict_r = run_sh(["install", "--name", "192.168.1.30", "--dir", str(unmarked_conflict),
                         "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"])
    assert conflict_r.returncode == 1, "Unmarked directory with conflicting files must be refused"
    assert (unmarked_conflict / ".env").read_text() == "USER_SECRET=keep\\n"
    assert (unmarked_conflict / "compose.yaml").read_text() == "services: {}\\n"
    assert not (unmarked_conflict / ".cendele-hub-install").exists()

    tamper_dir = tmp / "tamper"
    r = run_sh(["install", "--name", "192.168.1.30", "--version", "v0.9.9", "--dir", str(tamper_dir),
                "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"])
    assert r.returncode == 1 and not tamper_dir.exists(), f"Tamper must fail closed: {r.returncode} {r.stderr}"

    bad_pem = tmp / "malformed.crt"
    bad_pem.write_text("-----BEGIN CERTIFICATE-----\\nNOT_VALID_BASE64!!!\\n-----END CERTIFICATE-----\\n")
    tiny_der_pem = tmp / "tiny-der.crt"
    tiny_der_pem.write_text("-----BEGIN CERTIFICATE-----\\nMA==\\n-----END CERTIFICATE-----\\n")
    for idx, bad_cert in enumerate((bad_pem, tiny_der_pem)):
        bad_fp = run_sh(
            ["install", "--name", "10.10.0.9", "--dir", str(tmp / f"badpem-hub-{idx}"), "--project", f"hub-badpem-{idx}",
             "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"],
            env={**base_env, "ISSUER_PEM": str(bad_cert)},
        )
        assert bad_fp.returncode == 1, f"Malformed PEM {bad_cert.name} must fail DER decode: {bad_fp.stdout} {bad_fp.stderr}"
        assert "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855" not in bad_fp.stdout

    def assert_own_fingerprint(stdout_text):
        banner = "Cendele Hub installed and started."
        assert banner in stdout_text, f"Missing installer completion banner: {stdout_text}"
        summary = stdout_text.split(banner, 1)[1]
        assert re.search(rf"(?m)^Issuer SHA-256: {re.escape(expected_fp)}$", summary), f"Missing own fingerprint line in summary: {summary}"

    ipv6_dir = tmp / "ipv6-hub"
    r = run_sh(["install", "--name", "[fd00::1]", "--dir", str(ipv6_dir), "--project", "hub-v6",
                "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"])
    assert r.returncode == 0, f"IPv6 install failed: {r.stderr}\\n{r.stdout}"
    assert "https://[fd00::1]:8443/" in r.stdout
    assert_own_fingerprint(r.stdout)
    assert (ipv6_dir / ".env").stat().st_mode & 0o777 == 0o600
    env_text = (ipv6_dir / ".env").read_text()
    assert "COMPOSE_PROJECT_NAME=hub-v6" in env_text
    assert "CENDELE_BIND=fd00::1" in env_text
    assert "CENDELE_IMAGE=ghcr.io/feanorscodesl/cendele-hub:v1.0.0" in env_text

    no_openssl_bin = tmp / "no-openssl-bin"
    no_openssl_bin.mkdir()
    for tool in ("sh", "env", "awk", "base64", "od", "sha256sum", "curl", "mkdir", "chmod", "cp", "mv", "rm", "rmdir", "cat", "tr", "cut", "grep", "head", "mktemp", "dirname", "basename", "id", "stat"):
        found = shutil.which(tool)
        if found:
            os.symlink(found, no_openssl_bin / tool)
    os.symlink(docker_shim, no_openssl_bin / "docker")
    os.symlink(uname_shim, no_openssl_bin / "uname")
    fallback_dir = tmp / "fallback-fp"
    r = run_sh(
        ["install", "--name", "10.10.0.5", "--dir", str(fallback_dir), "--project", "hub-fb",
         "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"],
        env={**base_env, "PATH": str(no_openssl_bin)},
    )
    assert r.returncode == 0, f"Fallback DER fingerprint failed: {r.stderr}\\n{r.stdout}"
    assert_own_fingerprint(r.stdout)

    for idx, bad_cert in enumerate((bad_pem, tiny_der_pem)):
        bad_fb = run_sh(
            ["install", "--name", "10.10.0.10", "--dir", str(tmp / f"badpem-fb-{idx}"), "--project", f"hub-badfb-{idx}",
             "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"],
            env={**base_env, "PATH": str(no_openssl_bin), "ISSUER_PEM": str(bad_cert)},
        )
        assert bad_fb.returncode == 1, f"Fallback decoder must reject {bad_cert.name}"
        assert "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855" not in bad_fb.stdout

    mac_dir = tmp / "mac-hub"
    r = run_sh(
        ["install", "--name", "spark-hub.local", "--dir", str(mac_dir), "--project", "hub-mac",
         "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"],
        env={**base_env, "MOCK_UNAME": "Darwin"},
    )
    assert r.returncode == 0, f"macOS default bind failed: {r.stderr}\\n{r.stdout}"
    assert "CENDELE_BIND=0.0.0.0" in (mac_dir / ".env").read_text()

    pub_dir = tmp / "pub-hub"
    r = run_sh(["install", "--name", "hub.local", "--bind", "0.0.0.0", "--allow-public-bind",
                "--dir", str(pub_dir), "--project", "hub-pub",
                "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"])
    assert r.returncode == 0, f"Explicit --allow-public-bind failed: {r.stderr}"

    reinit = run_sh(["install", "--name", "[fd00::1]", "--dir", str(ipv6_dir), "--project", "hub-v6",
                     "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"])
    assert reinit.returncode == 1, "Re-init on initialized volume must fail"

    upg = run_sh(["upgrade", "--dir", str(ipv6_dir), "--version", "v2.0.0", "--no-pull"])
    assert upg.returncode == 0, f"Upgrade failed: {upg.stderr}\\n{upg.stdout}"
    assert "CENDELE_IMAGE=ghcr.io/feanorscodesl/cendele-hub:v2.0.0" in (ipv6_dir / ".env").read_text()
    assert ("2" * 64) in upg.stdout

    bad_upg = run_sh(
        ["upgrade", "--dir", str(ipv6_dir), "--version", "v2.0.0", "--no-pull"],
        env={**base_env, "MOCK_FORCE_CONTAINER_IMG": "sha256:" + ("9" * 64)},
    )
    assert bad_upg.returncode == 1, "Upgrade must fail when container image ID mismatches target"

    foreign_dir = tmp / "foreign"
    foreign_dir.mkdir()
    (foreign_dir / "keep.txt").write_text("do-not-delete")
    for bad_uninst in (
        ["uninstall", "--dir", str(foreign_dir), "--purge"],
        ["uninstall", "--dir", str(ipv6_dir), "--project", "cendele", "--purge"],
    ):
        r = run_sh(bad_uninst)
        assert r.returncode == 1, f"Expected purge refusal for {bad_uninst}"
    assert (foreign_dir / "keep.txt").is_file()

    vols_cur = json.loads((state_dir / "volumes.json").read_text())
    for idx, (fproj, flabels) in enumerate((
        ("fvol-empty", {"project": "", "logical": ""}),
        ("fvol-nolabel", {"project": "fvol-nolabel", "logical": ""}),
        ("fvol-wrong", {"project": "fvol-wrong", "logical": "other"}),
    )):
        fvol_name = f"{fproj}_state"
        vols_cur[fvol_name] = flabels
        (state_dir / "volumes.json").write_text(json.dumps(vols_cur))
        fdir = tmp / f"foreign-vol-{idx}"
        fdir.mkdir()
        (fdir / "compose.yaml").write_bytes(compose_bytes)
        (fdir / ".env").write_text(f"COMPOSE_PROJECT_NAME={fproj}\\nCENDELE_IMAGE=ghcr.io/feanorscodesl/cendele-hub:v1.0.0\\nCENDELE_BIND=127.0.0.1\\nCENDELE_PORT=8443\\nCENDELE_NAME=localhost\\n")
        (fdir / ".cendele-hub-install").write_text(f"MANAGED_BY=cendele-hub-installer\\nPROJECT={fproj}\\nVOLUME={fvol_name}\\n")
        fr = run_sh(["uninstall", "--dir", str(fdir), "--purge"])
        assert fr.returncode == 1, f"Foreign volume {fvol_name} ({flabels}) must be refused on purge"
        assert fvol_name in json.loads((state_dir / "volumes.json").read_text()), f"Foreign volume {fvol_name} was deleted!"

    inspect_err_r = run_sh(
        ["uninstall", "--dir", str(ipv6_dir), "--purge"],
        env={**base_env, "MOCK_VOL_INSPECT_ERR": 'Error: context "missing" not found'},
    )
    assert inspect_err_r.returncode == 1, "Generic 'not found' inspect error must fail closed"
    assert "hub-v6_state" in json.loads((state_dir / "volumes.json").read_text())

    (ipv6_dir / "extra.txt").write_text("user-file")
    keep = run_sh(["uninstall", "--dir", str(ipv6_dir)])
    assert keep.returncode == 0
    assert (ipv6_dir / "compose.yaml").is_file()
    purge = run_sh(["uninstall", "--dir", str(ipv6_dir), "--purge"])
    assert purge.returncode == 0, f"Purge failed: {purge.stderr}"
    assert not (ipv6_dir / "compose.yaml").exists()
    assert (ipv6_dir / "extra.txt").is_file()
    vols_after = json.loads((state_dir / "volumes.json").read_text())
    assert "hub-v6_state" not in vols_after
    assert "hub-v6_reports" in vols_after, "Additional user volume must be preserved on purge"
    assert "cendele_state" in vols_after, "Foreign source-build volume must be preserved"

    purge_mac = run_sh(["uninstall", "--dir", str(mac_dir), "--purge"], env={**base_env, "MOCK_UNAME": "Darwin"})
    assert purge_mac.returncode == 0 and not mac_dir.exists()

    httpd.shutdown()
    print("POSIX_HUB_OK")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
"""
            res = run_cmd([
                "docker", "run", "--rm", "--user", "root",
                "-e", f"EXPECTED_FP={expected_fp}",
                "-v", f"{tmp_path}:/work:ro",
                "--entrypoint", "python3",
                CHROMIUM_IMAGE, "-c", test_script,
            ], timeout=120)
            self.assertEqual(res.returncode, 0, f"{res.stderr}\n{res.stdout}")
            self.assertIn("POSIX_HUB_OK", res.stdout)

    def test_windows_installer_lifecycle(self) -> None:
        ps_script = ROOT / "deploy" / "hub" / "install.ps1"
        if os.name != "nt":
            text = ps_script.read_text(encoding="utf-8")
            for required in ("-Action", "$AllowPublicBind", "$Purge", "X509Certificate2", ".cendele-hub-install", "COMPOSE_PROJECT_NAME"):
                self.assertIn(required.lstrip("-"), text)
            return

        base_image = os.environ[f"CENDELE_HUB_{native_arch().upper()}"]
        v2_tag = f"cendele/hub:inst01-ps-v2-{secrets.token_hex(4)}"
        v2_id = make_distinct_hub_image(base_image, v2_tag)
        project = f"cendele-inst01-ps-{secrets.token_hex(4)}"
        foreign_proj = f"cendele-foreign-{secrets.token_hex(4)}"
        foreign_vol = f"{foreign_proj}_state"
        foreign_proj_nolabel = f"cendele-foreign-nl-{secrets.token_hex(4)}"
        foreign_vol_nolabel = f"{foreign_proj_nolabel}_state"
        extra_vol = f"{project}_reports"
        port = free_loopback_port()

        with tempfile.TemporaryDirectory(prefix="cendele-win-hub-") as tmp:
            tmp_path = Path(tmp)
            rel_root = tmp_path / "rel"
            (rel_root / "v1.0.0").mkdir(parents=True)
            compose_bytes = (ROOT / "deploy" / "hub" / "compose.release.yaml").read_bytes()
            (rel_root / "v1.0.0" / "compose.yaml").write_bytes(compose_bytes)
            good_sum = hashlib.sha256(compose_bytes).hexdigest()
            (rel_root / "v1.0.0" / "SHA256SUMS").write_text(f"{good_sum}  compose.yaml\n", encoding="utf-8")
            (rel_root / "v0.9.9").mkdir(parents=True)
            (rel_root / "v0.9.9" / "compose.yaml").write_bytes(compose_bytes)
            (rel_root / "v0.9.9" / "SHA256SUMS").write_text(("0" * 64) + "  compose.yaml\n", encoding="utf-8")

            install_dir = tmp_path / "hub dir"
            foreign_dir = tmp_path / "foreign"
            foreign_dir.mkdir()
            (foreign_dir / "keep.txt").write_text("owned", encoding="utf-8")
            conflict_dir = tmp_path / "unmarked-conflict"
            conflict_dir.mkdir()
            (conflict_dir / ".env").write_text("EXISTING=1\n", encoding="utf-8")
            (conflict_dir / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
            tamper_dir = tmp_path / "tamper"

            foreign_vol_dir = tmp_path / "foreign-vol-dir"
            foreign_vol_dir.mkdir()
            (foreign_vol_dir / "compose.yaml").write_bytes(compose_bytes)
            (foreign_vol_dir / ".env").write_text(
                f"COMPOSE_PROJECT_NAME={foreign_proj}\nCENDELE_IMAGE={base_image}\nCENDELE_BIND=127.0.0.1\nCENDELE_PORT={port}\nCENDELE_NAME=localhost\n",
                encoding="utf-8",
            )
            (foreign_vol_dir / ".cendele-hub-install").write_text(
                f"MANAGED_BY=cendele-hub-installer\nPROJECT={foreign_proj}\nVOLUME={foreign_vol}\n",
                encoding="utf-8",
            )

            foreign_vol_nl_dir = tmp_path / "foreign-vol-nl-dir"
            foreign_vol_nl_dir.mkdir()
            (foreign_vol_nl_dir / "compose.yaml").write_bytes(compose_bytes)
            (foreign_vol_nl_dir / ".env").write_text(
                f"COMPOSE_PROJECT_NAME={foreign_proj_nolabel}\nCENDELE_IMAGE={base_image}\nCENDELE_BIND=127.0.0.1\nCENDELE_PORT={port}\nCENDELE_NAME=localhost\n",
                encoding="utf-8",
            )
            (foreign_vol_nl_dir / ".cendele-hub-install").write_text(
                f"MANAGED_BY=cendele-hub-installer\nPROJECT={foreign_proj_nolabel}\nVOLUME={foreign_vol_nolabel}\n",
                encoding="utf-8",
            )

            docker("volume", "create", foreign_vol)
            docker("volume", "create", "--label", f"com.docker.compose.project={foreign_proj_nolabel}", foreign_vol_nolabel)
            try:
                with ReleaseFixtureServer(rel_root, latest_tag="v1.0.0") as srv:
                    env = {**os.environ, "CENDELE_IMAGE": "hostile/override:wrong"}

                    def run_ps(args: list[str], stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
                        return run_cmd(
                            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script), *args],
                            env=env,
                            stdin_text=stdin_text,
                        )

                    bad_unres = run_ps([
                        "-Action", "install", "-Name", "localhost", "-Bind", "127.0.0.1", "-Port", str(port),
                        "-Dir", str(tmp_path / "unres"),
                        "-ReleaseBase", f"http://127.0.0.1:{srv.port}/missing-endpoint", "-NoPull",
                    ])
                    self.assertEqual(bad_unres.returncode, 1)
                    self.assertFalse((tmp_path / "unres").exists())

                    bad_conflict = run_ps([
                        "-Action", "install", "-Name", "localhost", "-Bind", "127.0.0.1", "-Port", str(port),
                        "-Dir", str(conflict_dir), "-Image", base_image, "-Project", project,
                        "-ComposeFile", str(ROOT / "deploy" / "hub" / "compose.release.yaml"), "-NoPull",
                    ])
                    self.assertEqual(bad_conflict.returncode, 1)
                    self.assertEqual((conflict_dir / ".env").read_text(encoding="utf-8"), "EXISTING=1\n")
                    self.assertFalse((conflict_dir / ".cendele-hub-install").exists())

                    bad_tamper = run_ps([
                        "-Action", "install", "-Name", "localhost", "-Bind", "127.0.0.1", "-Port", str(port),
                        "-Version", "v0.9.9", "-Dir", str(tamper_dir),
                        "-ReleaseBase", f"http://127.0.0.1:{srv.port}/releases", "-NoPull",
                    ])
                    self.assertEqual(bad_tamper.returncode, 1)
                    self.assertFalse(tamper_dir.exists())

                    pw = secrets.token_urlsafe(24)
                    inst = run_ps([
                        "-Action", "install", "-Name", "localhost", "-Bind", "127.0.0.1", "-Port", str(port),
                        "-Dir", str(install_dir), "-Image", base_image, "-Project", project,
                        "-ReleaseBase", f"http://127.0.0.1:{srv.port}/releases", "-NoPull",
                    ], stdin_text=pw + "\n")
                    self.assertEqual(inst.returncode, 0, f"{inst.stderr}\n{inst.stdout}")

                    cert_path = install_dir / "cendele.crt"
                    self.assertTrue(cert_path.is_file())
                    issuer_pem = cert_path.read_text(encoding="utf-8")
                    expected_fp = fingerprint(ssl.PEM_cert_to_DER_cert(issuer_pem))
                    banner = "Cendele Hub installed and started."
                    self.assertIn(banner, inst.stdout)
                    summary_block = inst.stdout.split(banner, 1)[1]
                    self.assertRegex(summary_block, rf"(?im)^Issuer SHA-256:\s*{re.escape(expected_fp)}\r?$")

                    bare_cfg = run_cmd(["docker", "compose", "config"], cwd=install_dir)
                    self.assertEqual(bare_cfg.returncode, 0, bare_cfg.stderr)
                    self.assertRegex(bare_cfg.stdout, rf"(?m)^name:\s*{re.escape(project)}\r?$")

                    ctx = ssl.create_default_context(cadata=issuer_pem)
                    ctx.hostname_checks_common_name = False

                    def login_ready() -> bool:
                        try:
                            with socket.create_connection(("127.0.0.1", port), timeout=2) as raw:
                                with ctx.wrap_socket(raw, server_hostname="localhost") as tls:
                                    tls.sendall(f"GET /login HTTP/1.1\r\nHost: localhost:{port}\r\nConnection: close\r\n\r\n".encode())
                                    return b"200 OK" in tls.recv(2048)
                        except OSError:
                            return False

                    wait_until(login_ready, "Waiting for installed Hub HTTPS /login")

                    reinit = run_ps([
                        "-Action", "install", "-Name", "localhost", "-Bind", "127.0.0.1", "-Port", str(port),
                        "-Dir", str(install_dir), "-Image", base_image, "-Project", project,
                        "-ComposeFile", str(ROOT / "deploy" / "hub" / "compose.release.yaml"), "-NoPull",
                    ], stdin_text=pw + "\n")
                    self.assertEqual(reinit.returncode, 1)

                    upg = run_ps([
                        "-Action", "upgrade", "-Dir", str(install_dir), "-Image", v2_tag, "-NoPull",
                    ])
                    self.assertEqual(upg.returncode, 0, f"{upg.stderr}\n{upg.stdout}")
                    self.assertIn(v2_id, upg.stdout)
                    wait_until(login_ready, "Waiting for upgraded Hub HTTPS /login")

                    self.assertEqual(run_ps(["-Action", "uninstall", "-Dir", str(foreign_dir), "-Purge"]).returncode, 1)
                    self.assertTrue((foreign_dir / "keep.txt").is_file())
                    self.assertEqual(run_ps(["-Action", "uninstall", "-Dir", str(install_dir), "-Project", "cendele", "-Purge"]).returncode, 1)
                    self.assertEqual(run_ps(["-Action", "uninstall", "-Dir", str(foreign_vol_dir), "-Purge"]).returncode, 1)
                    docker("volume", "inspect", foreign_vol)
                    self.assertEqual(run_ps(["-Action", "uninstall", "-Dir", str(foreign_vol_nl_dir), "-Purge"]).returncode, 1)
                    docker("volume", "inspect", foreign_vol_nolabel)

                    docker("volume", "create", "--label", f"com.docker.compose.project={project}", "--label", "com.docker.compose.volume=reports", extra_vol)
                    compose_with_extra = (install_dir / "compose.yaml").read_text(encoding="utf-8") + "  reports:\n"
                    (install_dir / "compose.yaml").write_text(compose_with_extra, encoding="utf-8")

                    (install_dir / "user-note.txt").write_text("keep", encoding="utf-8")
                    self.assertEqual(run_ps(["-Action", "uninstall", "-Dir", str(install_dir)]).returncode, 0)
                    self.assertTrue((install_dir / "compose.yaml").is_file())
                    purge_r = run_ps(["-Action", "uninstall", "-Dir", str(install_dir), "-Purge"])
                    self.assertEqual(purge_r.returncode, 0, f"{purge_r.stderr}\n{purge_r.stdout}")
                    self.assertFalse((install_dir / "compose.yaml").exists())
                    self.assertTrue((install_dir / "user-note.txt").is_file())
                    docker("volume", "inspect", extra_vol)
                    gone = subprocess.run(["docker", "volume", "inspect", f"{project}_state"], capture_output=True)
                    self.assertNotEqual(gone.returncode, 0)
            finally:
                subprocess.run(
                    ["docker", "compose", "-p", project, "-f", str(ROOT / "deploy" / "hub" / "compose.release.yaml"), "down"],
                    env={**os.environ, "CENDELE_BIND": "127.0.0.1", "CENDELE_PORT": str(port), "CENDELE_IMAGE": base_image},
                    capture_output=True,
                )
                subprocess.run(["docker", "volume", "rm", "-f", f"{project}_state", extra_vol, foreign_vol, foreign_vol_nolabel], capture_output=True)
                subprocess.run(["docker", "rmi", "-f", v2_tag], capture_output=True)


class ReleasePackagingAndDebLifecycle(unittest.TestCase):
    def test_packaging_rejects_missing_or_duplicate_removal_includes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cendele-invalid-script-") as tmp:
            out = Path(tmp) / "release"
            for flag, name in (("--agent-installer-sh", "install-agent.sh"), ("--agent-uninstall-sh", "uninstall.sh")):
                template = ROOT / "deploy" / "agent" / name
                broken = Path(tmp) / name
                for copies in (0, 2):
                    with self.subTest(script=name, copies=copies):
                        broken.write_bytes(b"#!/bin/sh\n" + template.read_bytes() * copies)
                        res = run_packager("v0.1.0", out, flag, str(broken))
                        self.assertEqual(res.returncode, 2, res.stderr)
                        self.assertIn(name, res.stderr)
                        self.assertFalse(out.exists())

    def test_purge_retries_busy_account_and_preserves_shared_groups(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cendele-purge-") as tmp:
            package_release_dir("v0.1.0", Path(tmp))
            script = r"""
set -eu
tar -xzf /release/cendele-agent_0.1.0_linux_arm64.tar.gz -C /tmp
bundle=/tmp/cendele-agent_0.1.0_linux_arm64
mkdir /tmp/installer /tmp/uninstaller
cp /release/install-agent.sh /tmp/installer/
cp "$bundle/uninstall.sh" /tmp/uninstaller/
meta=/var/lib/cendele-install
account=$meta/created-account
unit=/etc/systemd/system/cendele-agent.service
binary=/usr/local/bin/cendele

install_agent() {
    case "$method" in
        deb|installer-deb) dpkg --force-depends -i /release/cendele-agent_0.1.0_arm64.deb ;;
        checkout-*) sh /checkout/install.sh "$bundle/cendele" ;;
        *) sh "$bundle/install.sh" "$bundle/cendele" ;;
    esac
    test "$(stat -c %u:%a "$account")" = 0:600
    test "$(stat -c %u:%a "$meta/configured")" = 0:600
}

remove_agent() {
    case "$method" in
        deb) dpkg -P cendele-agent ;;
        installer-*) sh /tmp/installer/install-agent.sh uninstall --purge ;;
        tarball) sh /tmp/uninstaller/uninstall.sh --purge ;;
        checkout-installer) sh /checkout/install-agent.sh uninstall --purge ;;
        checkout-uninstaller) sh /checkout/uninstall.sh --purge ;;
    esac
}

for method in deb installer-deb installer-tarball tarball checkout-installer checkout-uninstaller; do
    echo "Testing $method"
    for membership in primary supplementary; do
        install_agent
        case "$membership" in
            primary) useradd --system -g cendele other ;;
            supplementary) useradd --system -g users -G cendele other ;;
        esac
        remove_agent
        if getent passwd cendele; then exit 1; fi
        getent group cendele
        id -Gn other | grep -qw cendele
        userdel other
        groupdel cendele
    done

    install_agent
    setpriv --reuid=cendele --regid=cendele --clear-groups sh -c 'touch /var/lib/cendele/ready; exec sleep 120' &
    busy=$!
    until test -e /var/lib/cendele/ready; do
        kill -0 "$busy"
        sleep .01
    done
    test "$(stat -c %u /proc/$busy)" = "$(id -u cendele)"
    test -d "/proc/$busy/root"
    if remove_agent 2>/tmp/purge.err; then
        cat /tmp/purge.err >&2
        getent passwd cendele
        ls -l "$account" || true
        echo "$method reported success with a busy account" >&2
        exit 1
    else
        rc=$?
    fi
    cat /tmp/purge.err >&2
    grep -q 'stop its processes and retry the same purge command' /tmp/purge.err
    case "$method" in deb|installer-deb) test "$rc" = 1 ;; esac
    getent passwd cendele
    test "$(stat -c %u:%a "$account")" = 0:600
    test ! -e "$meta/configured"
    test ! -e /var/lib/cendele
    test ! -e /etc/cendele
    kill "$busy"
    wait "$busy" || true
    mkdir /etc/cendele
    touch /etc/cendele/foreign
    remove_agent
    remove_agent
    test ! -e "$meta"
    test ! -e /var/lib/cendele
    test -f /etc/cendele/foreign
    rm /etc/cendele/foreign
    rmdir /etc/cendele
    test ! -e "$unit"
    test ! -e "$binary"
    if getent passwd cendele || getent group cendele; then exit 1; fi
done

echo 'exit 70' > /tmp/installer/removal.sh
echo 'exit 70' > /tmp/uninstaller/removal.sh
for method in deb installer-tarball tarball; do
    echo "Testing $method ownership"
    install_agent
    touch /var/lib/cendele/credential
    mv /etc/cendele /tmp/owned
    ln -s /tmp/owned /etc/cendele
    if remove_agent; then exit 1; fi
    test -L /etc/cendele
    test -f /var/lib/cendele/credential
    test -f "$account"
    rm /etc/cendele
    mv /tmp/owned /etc/cendele

    chown cendele "$account" "$meta/configured"
    remove_agent
    getent passwd cendele
    test -f /var/lib/cendele/credential
    test -d /etc/cendele
    test -f "$account"
    test -f "$meta/configured"
    rm "$account" "$meta/configured"
    sh "$bundle/install.sh" "$bundle/cendele"
    test ! -e "$account"
    sh /tmp/uninstaller/uninstall.sh --purge
    test ! -e /var/lib/cendele
    getent passwd cendele
    userdel cendele
done

method=tarball
sed -i '/^USERGROUPS_ENAB/cUSERGROUPS_ENAB no' /etc/login.defs
install_agent
remove_agent
if getent group cendele; then exit 1; fi
install_agent
usermod -s /bin/bash cendele
mv "$unit" /tmp/custom-unit
ln -s /tmp/custom-unit "$unit"
sh /tmp/uninstaller/uninstall.sh --force
test -L "$unit"
test -x "$binary"
rm "$unit"
printf 'Custom unit\n' > "$unit"
sh /tmp/uninstaller/uninstall.sh
test -f "$unit"
test -x "$binary"
sh /tmp/uninstaller/uninstall.sh --force --purge
test ! -e "$unit"
test ! -e "$binary"
getent passwd cendele
echo "PURGE_OK"
"""
            res = run_cmd([
                "docker", "run", "--rm", "--network", "none", "--cap-add", "SYS_PTRACE",
                "--platform", "linux/arm64",
                "-v", f"{tmp}:/release:ro",
                "-v", f"{ROOT / 'deploy' / 'agent'}:/checkout:ro",
                "ubuntu:24.04", "/bin/sh", "-c", script,
            ], timeout=240)
            self.assertEqual(res.returncode, 0, f"{res.stderr}\n{res.stdout}")
            self.assertIn("PURGE_OK", res.stdout)

    def test_deterministic_release_bundle_and_measure_archives(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cendele-pkg-det-") as tmp:
            tmp_path = Path(tmp)
            out_a = tmp_path / "run-a"
            out_b = tmp_path / "run-b"
            pre_out = tmp_path / "run-pre"
            package_release_dir("v0.1.0", out_a)
            package_release_dir("v0.1.0", out_b)
            package_release_dir("v0.1.1-rc.1", pre_out)

            reuse = run_packager("v0.2.0", out_a)
            self.assertEqual(reuse.returncode, 2)

            expected_files = sorted([
                "SHA256SUMS",
                "cendele-agent_0.1.0_arm64.deb",
                "cendele-agent_0.1.0_linux_arm64.tar.gz",
                "cendele-measure_0.1.0_linux_amd64.tar.gz",
                "cendele-measure_0.1.0_linux_arm64.tar.gz",
                "compose.yaml",
                "install-agent.sh",
                "install-hub.ps1",
                "install-hub.sh",
            ])
            actual_a = sorted(p.name for p in out_a.iterdir())
            actual_b = sorted(p.name for p in out_b.iterdir())
            self.assertEqual(actual_a, expected_files)
            self.assertEqual(actual_b, expected_files)
            for name in expected_files:
                self.assertEqual((out_a / name).read_bytes(), (out_b / name).read_bytes(), f"Non-deterministic artifact: {name}")

            self.assertTrue((pre_out / "cendele-agent_0.1.1~rc.1_arm64.deb").is_file())
            compose_text = (out_a / "compose.yaml").read_text(encoding="utf-8")
            self.assertIn("ghcr.io/feanorscodesl/cendele-hub:v0.1.0", compose_text)

            sums = {}
            for line in (out_a / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
                digest, fname = line.split("  ", 1)
                sums[fname] = digest
            self.assertEqual(sorted(sums), [n for n in expected_files if n != "SHA256SUMS"])
            for fname, digest in sums.items():
                self.assertEqual(hashlib.sha256((out_a / fname).read_bytes()).hexdigest(), digest)

            tags_file = tmp_path / "tags.txt"
            tags_file.write_text("v0.1.2\nv0.2.0\nv0.3.0-rc.1\n", encoding="utf-8")
            for ver, exp_latest, exp_minor in (
                ("v0.2.1", True, True),
                ("v0.1.3", False, True),
                ("v0.1.0", False, False),
                ("v0.3.0-rc.2", False, False),
            ):
                sel = run_cmd([sys.executable, str(ROOT / "scripts" / "package.py"), "--select-aliases",
                               "--version", ver, "--tags-file", str(tags_file)])
                self.assertEqual(sel.returncode, 0, sel.stderr)
                parsed = json.loads(sel.stdout)
                self.assertEqual(parsed["promote_latest"], exp_latest)
                self.assertEqual(parsed["promote_minor"], exp_minor)

            for arch in ("amd64", "arm64"):
                res = run_cmd([
                    "docker", "run", "--rm", "--platform", f"linux/{arch}",
                    "-v", f"{out_a}:/rel:ro",
                    "ubuntu:24.04", "/bin/sh", "-eu", "-c",
                    f"mkdir -p /tmp/m && tar -xzf /rel/cendele-measure_0.1.0_linux_{arch}.tar.gz -C /tmp/m "
                    f"&& test -f /tmp/m/cendele-measure_0.1.0_linux_{arch}/LICENSE "
                    f"&& set +e; out=\"$(/tmp/m/cendele-measure_0.1.0_linux_{arch}/cendele 2>&1)\"; rc=$?; set -e; "
                    f"test \"$rc\" -eq 2 && printf '%s\\n' \"$out\" | grep -q 'Usage: cendele measure compare'",
                ])
                self.assertEqual(res.returncode, 0, f"measure {arch} failed: {res.stderr}\n{res.stdout}")

    def test_arm64_deb_lifecycle_migration_and_ownership(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cendele-deb-arm64-") as tmp:
            tmp_path = Path(tmp)
            v1_dir = tmp_path / "v1"
            v2_dir = tmp_path / "v2"
            package_release_dir("v0.1.0", v1_dir)
            package_release_dir("v0.2.0", v2_dir)
            shutil.copyfile(ROOT / "deploy" / "agent" / "cendele-agent.service", tmp_path / "stock.service")

            script = r"""
set -eu
rm -f /etc/dpkg/dpkg.cfg.d/excludes
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends libssl3t64 >/dev/null

deb1=/work/v1/cendele-agent_0.1.0_arm64.deb
deb2=/work/v2/cendele-agent_0.2.0_arm64.deb

dpkg-deb --info "$deb1" | grep -q "Architecture: arm64"
dpkg-deb --info "$deb1" | grep -q "Depends: libssl3t64 | libssl3, systemd"
dpkg --compare-versions "0.1.1~rc.1" lt "0.1.1"

mkdir -p /tmp/shim
cat <<'EOF' > /tmp/shim/systemctl
#!/bin/sh
echo "$*" >> /tmp/systemctl.log
case "${1:-}" in
  is-enabled) test -f /tmp/sc-enabled ;;
  is-active) test -f /tmp/sc-active ;;
  *) exit 0 ;;
esac
EOF
chmod 0755 /tmp/shim/systemctl
export PATH="/tmp/shim:$PATH"
export CENDELE_SYSTEMCTL_TEST=1

for pair in 1:1 1:0 0:1 0:0; do
  en="${pair%:*}"
  ac="${pair#*:}"
  rm -f /tmp/sc-enabled /tmp/sc-active
  if [ "$en" = 1 ]; then touch /tmp/sc-enabled; fi
  if [ "$ac" = 1 ]; then touch /tmp/sc-active; fi
  install -D -m 0755 /bin/true /usr/local/bin/cendele
  install -D -m 0644 /work/stock.service /etc/systemd/system/cendele-agent.service
  mkdir -p /etc/systemd/system/multi-user.target.wants
  ln -sf /etc/systemd/system/cendele-agent.service /etc/systemd/system/multi-user.target.wants/cendele-agent.service
  : > /tmp/systemctl.log
  dpkg --force-depends -i "$deb1"
  test -x /usr/bin/cendele
  test -f /lib/systemd/system/cendele-agent.service
  test ! -e /etc/systemd/system/cendele-agent.service
  test ! -e /etc/systemd/system/multi-user.target.wants/cendele-agent.service
  test ! -e /usr/local/bin/cendele
  grep -q "^daemon-reload$" /tmp/systemctl.log
  if [ "$en" = 1 ]; then
    grep -q "^reenable cendele-agent.service$" /tmp/systemctl.log
  else
    if grep -q "^reenable cendele-agent.service$" /tmp/systemctl.log; then exit 1; fi
  fi
  if [ "$ac" = 1 ]; then
    grep -q "^restart cendele-agent.service$" /tmp/systemctl.log
  else
    if grep -q "^restart cendele-agent.service$" /tmp/systemctl.log; then exit 1; fi
  fi
  dpkg -P cendele-agent
done

dpkg --force-depends -i "$deb1"
grep -q "^ExecStart=/usr/bin/cendele agent run$" /lib/systemd/system/cendele-agent.service
test -f /usr/share/doc/cendele-agent/copyright
test -f /usr/share/doc/cendele-agent/curl-COPYING
test -f /usr/share/doc/cendele-agent/curl-version
test -f /usr/share/doc/cendele-agent/nvidia-COPYING
test -f /var/lib/cendele-install/configured
test -f /var/lib/cendele-install/created-account
test "$(stat -c %a /var/lib/cendele)" = "700"
test "$(stat -c %a /etc/cendele)" = "755"
test "$(stat -c %a /var/lib/cendele-install)" = "700"

set +e
usage="$(/usr/bin/cendele 2>&1)"
rc=$?
set -e
test "$rc" -eq 2
printf '%s\n' "$usage" | grep -q "Usage: cendele agent"

printf '{"hub":"https://hub:8443"}\n' > /var/lib/cendele/agent.json
chown cendele:cendele /var/lib/cendele/agent.json
chmod 0600 /var/lib/cendele/agent.json
printf '{"bindings":[]}\n' > /etc/cendele/agent.json

rm -f /tmp/sc-active
: > /tmp/systemctl.log
dpkg --force-depends -i "$deb2"
test -f /var/lib/cendele/agent.json
test -f /etc/cendele/agent.json
if grep -q "^restart cendele-agent.service$" /tmp/systemctl.log; then exit 1; fi

touch /tmp/sc-active
: > /tmp/systemctl.log
dpkg --force-depends -i "$deb1"
grep -q "^restart cendele-agent.service$" /tmp/systemctl.log

dpkg -r cendele-agent
test -f /var/lib/cendele/agent.json
test -f /etc/cendele/agent.json
getent passwd cendele >/dev/null
dpkg -P cendele-agent
test ! -e /var/lib/cendele
test ! -e /etc/cendele
test ! -e /var/lib/cendele-install
if getent passwd cendele >/dev/null; then exit 1; fi

install -D -m 0755 /bin/true /usr/local/bin/cendele
printf '[Unit]\nDescription=Custom\n' > /etc/systemd/system/cendele-agent.service
dpkg --force-depends -i "$deb1" 2>/tmp/custom.err
test -f /etc/systemd/system/cendele-agent.service
test -f /usr/local/bin/cendele
dpkg -P cendele-agent
rm -f /etc/systemd/system/cendele-agent.service /usr/local/bin/cendele

mkdir -p /var/lib/cendele-install
printf 'keep-meta-file\n' > /var/lib/cendele-install/keep
printf 'keep-preexisting-etc\n' > /etc/cendele
set +e
dpkg --force-depends -i "$deb1"
file_etc_rc=$?
set -e
test "$file_etc_rc" -ne 0
dpkg -P cendele-agent
test -f /etc/cendele
grep -q "^keep-preexisting-etc$" /etc/cendele
test -f /var/lib/cendele-install/keep
grep -q "^keep-meta-file$" /var/lib/cendele-install/keep
rm -f /etc/cendele

dpkg --force-depends -i "$deb1"
test -f /var/lib/cendele-install/configured
test -f /var/lib/cendele-install/keep
dpkg -P cendele-agent
test ! -e /var/lib/cendele-install/configured
test ! -e /var/lib/cendele-install/created-account
test -f /var/lib/cendele-install/keep
grep -q "^keep-meta-file$" /var/lib/cendele-install/keep
rm -rf /var/lib/cendele-install

useradd --system --user-group --home-dir /var/lib/cendele --no-create-home --shell /usr/sbin/nologin cendele
dpkg --force-depends -i "$deb1"
test ! -e /var/lib/cendele-install/created-account
su -s /bin/sh cendele -c 'printf "forged\n" > /var/lib/cendele/.cendele-managed-account'
dpkg -P cendele-agent
getent passwd cendele >/dev/null
userdel cendele
if getent group cendele >/dev/null 2>&1; then groupdel cendele || true; fi

useradd --system --shell /bin/bash --home-dir /tmp/custom-cendele cendele
set +e
dpkg --force-depends -i "$deb1"
fail_rc=$?
set -e
test "$fail_rc" -ne 0
dpkg -P cendele-agent
getent passwd cendele >/dev/null
echo "DEB_ARM64_OK"
"""
            res = run_cmd([
                "docker", "run", "--rm", "--platform", "linux/arm64",
                "-v", f"{tmp_path}:/work:ro",
                "ubuntu:24.04", "/bin/sh", "-c", script,
            ], timeout=240)
            self.assertEqual(res.returncode, 0, f"{res.stderr}\n{res.stdout}")
            self.assertIn("DEB_ARM64_OK", res.stdout)

    def test_verified_agent_installer_script_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cendele-agent-inst-") as tmp:
            tmp_path = Path(tmp)
            v1 = tmp_path / "v0.1.0"
            v2 = tmp_path / "v0.2.0"
            bad = tmp_path / "bad"
            package_release_dir("v0.1.0", v1)
            package_release_dir("v0.2.0", v2)
            shutil.copytree(v1, bad)
            (bad / "SHA256SUMS").write_text(("0" * 64) + "  cendele-agent_0.1.0_arm64.deb\n", encoding="utf-8")

            non_arm = run_cmd([
                "docker", "run", "--rm", "--platform", "linux/amd64",
                "-v", f"{v1}:/rel:ro",
                "ubuntu:24.04", "/bin/sh", "/rel/install-agent.sh", "install",
                "--release-base", "http://127.0.0.1:9",
            ])
            self.assertEqual(non_arm.returncode, 1)
            self.assertIn("ARM64", non_arm.stderr + non_arm.stdout)

            arm_script = r"""
set -eu
rm -f /etc/dpkg/dpkg.cfg.d/excludes
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends libssl3t64 curl python3 >/dev/null

python3 -c '
import http.server, pathlib, subprocess, threading
root = pathlib.Path("/work")
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        p = self.path.split("?", 1)[0]
        if p == "/releases/latest":
            self.send_response(302)
            self.send_header("Location", "/releases/tag/v0.1.0")
            self.end_headers()
            return
        if p == "/releases/tag/v0.1.0":
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
            self.wfile.write(b"ok"); return
        if p == "/badlatest/releases/latest/download":
            self.send_response(302)
            self.send_header("Location", "/badlatest/releases/latest/download/")
            self.end_headers()
            return
        if p == "/badlatest/releases/latest/download/":
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
            self.wfile.write(b"ok"); return
        if p.startswith("/badlatest/"):
            self.send_response(404); self.end_headers(); return
        if p.startswith("/releases/download/"):
            parts = p.lstrip("/").split("/", 3)
            target = root / parts[2] / parts[3] if len(parts) == 4 else root / "__missing__"
        else:
            target = root / p.lstrip("/")
        if not target.is_file():
            self.send_response(404); self.end_headers(); return
        data = target.read_bytes()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers()
        self.wfile.write(data)
    def log_message(self, *args): return
httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
port = httpd.server_address[1]
t = threading.Thread(target=httpd.serve_forever, daemon=True)
t.start()
try:
    bad_r = subprocess.run(["/bin/sh", "/work/v0.1.0/install-agent.sh", "install",
                            "--release-base", f"http://127.0.0.1:{port}/bad", "--no-apt"],
                           capture_output=True, text=True)
    assert bad_r.returncode == 1, f"Expected tamper rejection: {bad_r.returncode} {bad_r.stderr}"
    assert not pathlib.Path("/usr/bin/cendele").exists()

    bad_latest = subprocess.run(["/bin/sh", "/work/v0.1.0/install-agent.sh", "install",
                                 "--release-base", f"http://127.0.0.1:{port}/badlatest/releases", "--no-apt"],
                                capture_output=True, text=True)
    assert bad_latest.returncode == 1, f"Unresolved /latest/download/ must fail closed: {bad_latest.returncode} {bad_latest.stderr}"
    assert not pathlib.Path("/usr/bin/cendele").exists()

    ok_latest = subprocess.run(["/bin/sh", "/work/v0.1.0/install-agent.sh", "install",
                                "--release-base", f"http://127.0.0.1:{port}/releases"],
                               capture_output=True, text=True)
    assert ok_latest.returncode == 0, f"latest deb install failed: {ok_latest.stderr}\n{ok_latest.stdout}"
    assert pathlib.Path("/usr/bin/cendele").is_file()
    pathlib.Path("/var/lib/cendele/agent.json").write_text("{\"id\":\"keep\"}\n")

    upg_deb = subprocess.run(["/bin/sh", "/work/v0.2.0/install-agent.sh", "upgrade",
                              "--version", "v0.2.0",
                              "--release-base", f"http://127.0.0.1:{port}/releases", "--no-apt"],
                             capture_output=True, text=True)
    assert upg_deb.returncode == 0, f"deb upgrade failed: {upg_deb.stderr}\n{upg_deb.stdout}"
    assert pathlib.Path("/var/lib/cendele/agent.json").read_text() == "{\"id\":\"keep\"}\n"

    un_keep = subprocess.run(["/bin/sh", "/work/v0.2.0/install-agent.sh", "uninstall"],
                             capture_output=True, text=True)
    assert un_keep.returncode == 0
    assert pathlib.Path("/var/lib/cendele/agent.json").is_file()

    ok_tar_cross = subprocess.run(["/bin/sh", "/work/v0.1.0/install-agent.sh", "install",
                                   "--method", "tarball",
                                   "--release-base", f"http://127.0.0.1:{port}/releases"],
                                  capture_output=True, text=True)
    assert ok_tar_cross.returncode == 0, f"cross tarball install failed: {ok_tar_cross.stderr}\n{ok_tar_cross.stdout}"
    assert pathlib.Path("/usr/local/bin/cendele").is_file()

    upg_tar = subprocess.run(["/bin/sh", "/work/v0.2.0/install-agent.sh", "upgrade",
                              "--method", "tarball", "--version", "v0.2.0",
                              "--release-base", f"http://127.0.0.1:{port}/releases"],
                             capture_output=True, text=True)
    assert upg_tar.returncode == 0, f"tarball upgrade failed: {upg_tar.stderr}\n{upg_tar.stdout}"
    assert pathlib.Path("/var/lib/cendele/agent.json").read_text() == "{\"id\":\"keep\"}\n"

    cross_un_keep = subprocess.run(["/bin/sh", "/work/v0.2.0/install-agent.sh", "uninstall"],
                                   capture_output=True, text=True)
    assert cross_un_keep.returncode == 0, f"cross uninstall failed: {cross_un_keep.stderr}"
    assert not pathlib.Path("/usr/local/bin/cendele").exists(), "Tarball binary remained after cross-method uninstall"
    assert not pathlib.Path("/etc/systemd/system/cendele-agent.service").exists()
    assert pathlib.Path("/var/lib/cendele/agent.json").is_file()

    ok_tar_2 = subprocess.run(["/bin/sh", "/work/v0.2.0/install-agent.sh", "install",
                               "--method", "tarball", "--version", "v0.2.0",
                               "--release-base", f"http://127.0.0.1:{port}/releases"],
                              capture_output=True, text=True)
    assert ok_tar_2.returncode == 0
    cross_un_purge = subprocess.run(["/bin/sh", "/work/v0.2.0/install-agent.sh", "uninstall", "--purge"],
                                    capture_output=True, text=True)
    assert cross_un_purge.returncode == 0, f"cross purge failed: {cross_un_purge.stderr}"
    assert not pathlib.Path("/usr/local/bin/cendele").exists()
    assert not pathlib.Path("/var/lib/cendele").exists()
    assert not pathlib.Path("/var/lib/cendele-install").exists()

    pathlib.Path("/usr/local/bin").mkdir(parents=True, exist_ok=True)
    pathlib.Path("/usr/local/bin/cendele").write_text("#!/bin/sh\nexit 0\n")
    pathlib.Path("/usr/local/bin/cendele").chmod(0o755)
    pathlib.Path("/etc/systemd/system").mkdir(parents=True, exist_ok=True)
    pathlib.Path("/etc/systemd/system/cendele-agent.service").write_text("[Unit]\nDescription=Custom Admin Unit\n")
    deb_with_custom = subprocess.run(["/bin/sh", "/work/v0.2.0/install-agent.sh", "install",
                                      "--version", "v0.2.0",
                                      "--release-base", f"http://127.0.0.1:{port}/releases", "--no-apt"],
                                     capture_output=True, text=True)
    assert deb_with_custom.returncode == 0, f"deb over custom failed: {deb_with_custom.stderr}"
    assert pathlib.Path("/etc/systemd/system/cendele-agent.service").is_file()
    assert pathlib.Path("/usr/local/bin/cendele").is_file()
    custom_un = subprocess.run(["/bin/sh", "/work/v0.2.0/install-agent.sh", "uninstall"],
                               capture_output=True, text=True)
    assert custom_un.returncode == 0, f"uninstall preserving custom failed: {custom_un.stderr}"
    assert pathlib.Path("/etc/systemd/system/cendele-agent.service").is_file(), "Customized unit was removed without --force"
    assert pathlib.Path("/usr/local/bin/cendele").is_file(), "Custom unit binary /usr/local/bin/cendele was removed without --force"
    pathlib.Path("/var/lib/cendele-install/keep").write_text("keep-me\n")
    custom_force_purge = subprocess.run(["/bin/sh", "/work/v0.2.0/install-agent.sh", "uninstall", "--purge", "--force"],
                                        capture_output=True, text=True)
    assert custom_force_purge.returncode == 0, f"force purge failed: {custom_force_purge.stderr}"
    assert not pathlib.Path("/etc/systemd/system/cendele-agent.service").exists()
    assert not pathlib.Path("/usr/local/bin/cendele").exists()
    assert pathlib.Path("/var/lib/cendele-install/keep").read_text() == "keep-me\n"
    assert not pathlib.Path("/var/lib/cendele-install/configured").exists()
    print("AGENT_INSTALLER_OK")
finally:
    httpd.shutdown()
'
"""
            res = run_cmd([
                "docker", "run", "--rm", "--platform", "linux/arm64",
                "-v", f"{tmp_path}:/work:ro",
                "ubuntu:24.04", "/bin/sh", "-c", arm_script,
            ], timeout=240)
            self.assertEqual(res.returncode, 0, f"{res.stderr}\n{res.stdout}")
            self.assertIn("AGENT_INSTALLER_OK", res.stdout)


class SuiteReporting(unittest.TestCase):
    def setUp(self) -> None:
        from scripts import harness

        self.stories = harness.select_stories("all")
        self.attempted = []
        self.output = io.StringIO()
        self.errors = io.StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.errors))
        self.enterContext(patch.object(harness.subprocess, "check_output", return_value="amd64"))

    def run_checks(self, failures: dict[str, int], selector: str = "all", live: bool = False,
                   setup_failure: bool = False) -> None:
        from scripts import harness

        def launch(*args, env=None):
            path = Path(args[1])
            if path.parent in (harness.TESTS / "cases", harness.TESTS / "live"):
                self.attempted.append(path.stem)
                if path.stem in failures:
                    raise subprocess.CalledProcessError(failures[path.stem], args)
            elif setup_failure:
                raise subprocess.CalledProcessError(1, args)

        with patch.object(sys, "argv", ["check", selector]), patch.object(harness, "invoke", launch):
            harness.run(live)

    def test_all_reports_each_failure_and_finishes_the_inventory(self) -> None:
        first, second = self.stories[:2]
        with self.assertRaises(SystemExit) as failure:
            self.run_checks({first: 1, second: 2})
        self.assertEqual(self.attempted, self.stories)
        self.assertIn(f"{first}, {second}", str(failure.exception))
        self.assertIn(f"Failed {first} (exit 1)", self.errors.getvalue())
        self.assertIn(f"Failed {second} (exit 2)", self.errors.getvalue())
        self.assertNotIn("Passed", self.output.getvalue())

    def test_all_passes_only_after_the_complete_inventory(self) -> None:
        self.run_checks({})
        self.assertEqual(self.attempted, self.stories)
        self.assertIn(f"Passed {len(self.stories)} story suites", self.output.getvalue())

    def test_setup_failure_stops_before_any_suite(self) -> None:
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_checks({}, setup_failure=True)
        self.assertEqual(self.attempted, [])

    def test_single_live_and_interrupted_runs_stop_immediately(self) -> None:
        first = self.stories[0]
        for selector, live, code in ((first, False, 1), ("all", True, 1), ("all", False, -2),
                                     ("all", False, 130), ("all", False, 0xC000013A)):
            with self.subTest(selector=selector, live=live, code=code):
                self.attempted.clear()
                with self.assertRaises(subprocess.CalledProcessError):
                    self.run_checks({first: code}, selector, live)
                self.assertEqual(self.attempted, [first])


class WorkflowContracts(unittest.TestCase):
    def test_selects_each_linux_image_by_its_own_digest_before_running_docker(self) -> None:
        from scripts.check_release import hub_smoke_commands

        amd64 = {"platform": {"os": "linux", "architecture": "amd64"}, "digest": "sha256:" + "a" * 64}
        arm64 = {"platform": {"os": "linux", "architecture": "arm64"}, "digest": "sha256:" + "b" * 64}
        attestation = {
            "platform": arm64["platform"], "digest": "sha256:" + "c" * 64,
            "annotations": {"vnd.docker.reference.type": "attestation-manifest"},
        }
        windows = {"platform": {"os": "windows", "architecture": "amd64"}, "digest": "sha256:" + "d" * 64}
        commands = hub_smoke_commands({"manifests": [arm64, amd64, attestation, windows]})
        self.assertEqual(len(commands), 2)
        for command, image in zip(commands, [amd64, arm64], strict=True):
            platform = "linux/" + image["platform"]["architecture"]
            self.assertEqual(command[:2], ["docker", "run"])
            self.assertEqual(command[command.index("--platform") + 1], platform)
            self.assertEqual(command[command.index("--pull") + 1], "always")
            self.assertEqual(command[-2:], ["ghcr.io/feanorscodesl/cendele-hub@" + image["digest"], "hub"])

        for missing, images in (
            ("amd64", [arm64, windows]),
            ("arm64", [amd64, attestation]),
            ("arm64", [amd64, dict(arm64, digest="invalid")]),
        ):
            with self.subTest(missing=missing, manifests=images), self.assertRaisesRegex(ValueError, "linux/" + missing):
                hub_smoke_commands({"manifests": images})

    def test_ci_and_release_workflow_contracts(self) -> None:
        try:
            import yaml
        except ImportError:
            self.fail("INST-01 requires PyYAML to verify CI and release workflow contracts")

        ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        rel_text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        ci = yaml.safe_load(ci_text)
        rel = yaml.safe_load(rel_text)
        self.assertEqual(ci["permissions"], {"contents": "read"})
        self.assertEqual(set(ci["jobs"]), {"docs-and-static", "windows-scripts", "gate-1"})
        self.assertEqual(ci["jobs"]["windows-scripts"]["runs-on"], "windows-latest")
        self.assertTrue(ci["concurrency"]["cancel-in-progress"])
        self.assertFalse(rel["concurrency"]["cancel-in-progress"])
        for permission in ("attestations", "packages", "contents"):
            self.assertEqual(rel["permissions"][permission], "write")
        release = rel["jobs"]["release"]
        self.assertEqual(release["needs"], "validate")
        steps = release["steps"]
        order = [step.get("id") for step in steps]

        def required(step_id: str) -> dict:
            self.assertEqual(order.count(step_id), 1, step_id)
            step = steps[order.index(step_id)]
            self.assertFalse(step.get("continue-on-error", False), step_id)
            return step

        for step_id in ("hub-tag-check", "hub-digest", "smoke-hub", "verify-bundle", "verify-agent",
                        "verify-measure", "publish-release", "promote-aliases"):
            self.assertNotIn("if", required(step_id), step_id)
        self.assertEqual(required("hub-image")["if"], "steps.hub-tag-check.outputs.exists != 'true'")
        self.assertLess(order.index("hub-tag-check"), order.index("hub-image"))
        self.assertLess(order.index("hub-image"), order.index("hub-digest"))
        self.assertLess(order.index("hub-digest"), order.index("smoke-hub"))
        self.assertLess(order.index("smoke-hub"), order.index("verify-bundle"))
        for check in ("verify-agent", "verify-measure"):
            self.assertLess(order.index("verify-bundle"), order.index(check))
        self.assertEqual(required("smoke-hub")["run"].split(), ["python3", "scripts/check_release.py"])
        self.assertEqual(required("smoke-hub")["env"]["HUB_DIGEST"], "${{ steps.hub-digest.outputs.digest }}")
        for step_id in ("attest-hub", "attest-files"):
            step = required(step_id)
            self.assertEqual(step["if"], "github.event.repository.private == false")
            self.assertEqual(step["uses"].split("@")[0], "actions/attest-build-provenance")
            for check in ("verify-agent", "verify-measure"):
                self.assertLess(order.index(check), order.index(step_id))
            self.assertLess(order.index(step_id), order.index("publish-release"))
        self.assertLess(order.index("publish-release"), order.index("promote-aliases"))
        self.assertEqual(required("promote-aliases")["env"]["HUB_DIGEST"], required("smoke-hub")["env"]["HUB_DIGEST"])

        self.assertIn('for script in ', ci_text)
        self.assertIn('sh -n "$script"', ci_text)
        self.assertIn("python3 scripts/check.py all", ci_text)
        self.assertIn("python3 scripts/check.py INST-01", rel_text)
        self.assertIn("scripts/package.py --select-aliases", rel_text)
        self.assertIn("--prerelease", rel_text)
        self.assertIn("SHA256SUMS", rel_text)
        self.assertNotIn("ghcr.io/feanorscodesl/cendele-hub:latest", rel_text)
        self.assertNotIn("\n              ! getent", rel_text)


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
