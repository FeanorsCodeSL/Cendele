import hashlib
import http.server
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
from pathlib import Path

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
    dockerfile = f"FROM {base_image}\nLABEL org.cendele.test.version=\"{tag}\"\n"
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


def package_release_dir(version: str, out_dir: Path, arch: str = "arm64") -> None:
    agent_dir = os.environ["CENDELE_EXPORT_AGENT_ARM64"]
    measure_amd64 = os.environ["CENDELE_EXPORT_MEASURE_AMD64"]
    measure_arm64 = os.environ["CENDELE_EXPORT_MEASURE_ARM64"]
    res = run_cmd([
        sys.executable,
        str(ROOT / "scripts" / "package.py"),
        "--version", version,
        "--out", str(out_dir),
        "--agent-dir", agent_dir,
        "--agent-arch", arch,
        "--measure-amd64-dir", measure_amd64,
        "--measure-arm64-dir", measure_arm64,
    ])
    if res.returncode != 0:
        raise AssertionError(f"package.py failed: {res.stderr}\n{res.stdout}")


class HubInstallLifecycle(unittest.TestCase):
    def test_release_compose_and_posix_installer(self) -> None:
        for bind in ("127.0.0.1", "::1", "0.0.0.0"):
            res = run_cmd(
                ["docker", "compose", "-f", "deploy/hub/compose.release.yaml", "config", "-q"],
                env={**os.environ, "CENDELE_BIND": bind},
            )
            self.assertEqual(res.returncode, 0, res.stderr)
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
import hashlib, http.server, json, os, pathlib, shutil, socket, subprocess, tempfile, threading

work = pathlib.Path("/work")
install_sh = work / "install.sh"
compose_tpl = work / "compose.release.yaml"
issuer_pem = (work / "issuer.crt").read_bytes()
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
    vols = read_json("volumes.json", {})
    if vol in vols:
        print(vols[vol])
        raise SystemExit(0)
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
        vols[vol_name] = project
        write_json("volumes.json", vols)
        print("/data/issuer.crt " + os.environ["EXPECTED_FP"])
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
        containers = read_json("containers.json", {})
        containers.pop(f"cid-{project}", None)
        write_json("containers.json", containers)
        if "-v" in args:
            vols = read_json("volumes.json", {})
            vols.pop(vol_name, None)
            write_json("volumes.json", vols)
            inited = read_json("inited.json", {})
            inited.pop(vol_name, None)
            write_json("inited.json", inited)
        raise SystemExit(0)
raise SystemExit(0)
''', encoding="utf-8")
    docker_shim.chmod(0o755)
    (state_dir / "images.json").write_text(json.dumps({
        "ghcr.io/feanorscodesl/cendele-hub:v1.0.0": "sha256:" + ("1" * 64),
        "ghcr.io/feanorscodesl/cendele-hub:v2.0.0": "sha256:" + ("2" * 64),
    }))
    (state_dir / "volumes.json").write_text(json.dumps({"cendele_state": "cendele"}))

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

    tamper_dir = tmp / "tamper"
    r = run_sh(["install", "--name", "192.168.1.30", "--version", "v0.9.9", "--dir", str(tamper_dir),
                "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"])
    assert r.returncode == 1 and not tamper_dir.exists(), f"Tamper must fail closed: {r.returncode} {r.stderr}"

    ipv6_dir = tmp / "ipv6-hub"
    r = run_sh(["install", "--name", "[fd00::1]", "--dir", str(ipv6_dir), "--project", "hub-v6",
                "--release-base", f"http://127.0.0.1:{port}/releases", "--no-pull"])
    assert r.returncode == 0, f"IPv6 install failed: {r.stderr}\\n{r.stdout}"
    assert "https://[fd00::1]:8443/" in r.stdout
    assert expected_fp in r.stdout.lower()
    assert (ipv6_dir / ".env").stat().st_mode & 0o777 == 0o600
    env_text = (ipv6_dir / ".env").read_text()
    assert "CENDELE_BIND=fd00::1" in env_text
    assert "CENDELE_IMAGE=ghcr.io/feanorscodesl/cendele-hub:v1.0.0" in env_text

    no_openssl_bin = tmp / "no-openssl-bin"
    no_openssl_bin.mkdir()
    for tool in ("sh", "env", "awk", "base64", "sha256sum", "curl", "mkdir", "chmod", "cp", "mv", "rm", "rmdir", "cat", "tr", "cut", "grep", "head", "mktemp", "dirname", "basename", "id", "stat"):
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
    assert expected_fp in r.stdout.lower(), f"Fallback fingerprint mismatch: {r.stdout}"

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

    (ipv6_dir / "extra.txt").write_text("user-file")
    keep = run_sh(["uninstall", "--dir", str(ipv6_dir)])
    assert keep.returncode == 0
    assert (ipv6_dir / "compose.yaml").is_file()
    purge = run_sh(["uninstall", "--dir", str(ipv6_dir), "--purge"])
    assert purge.returncode == 0
    assert not (ipv6_dir / "compose.yaml").exists()
    assert (ipv6_dir / "extra.txt").is_file()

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
            for required in ("-Action", "$AllowPublicBind", "$Purge", "X509Certificate2", ".cendele-hub-install"):
                self.assertIn(required.lstrip("-"), text)
            return

        base_image = os.environ[f"CENDELE_HUB_{native_arch().upper()}"]
        v2_tag = f"cendele/hub:inst01-ps-v2-{secrets.token_hex(4)}"
        v2_id = make_distinct_hub_image(base_image, v2_tag)
        project = f"cendele-inst01-ps-{secrets.token_hex(4)}"
        foreign_vol = f"cendele_foreign_{secrets.token_hex(4)}_state"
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
            tamper_dir = tmp_path / "tamper"

            docker("volume", "create", foreign_vol)
            try:
                with ReleaseFixtureServer(rel_root, latest_tag="v1.0.0") as srv:
                    env = {**os.environ, "CENDELE_IMAGE": "hostile/override:wrong"}

                    def run_ps(args: list[str], stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
                        return run_cmd(
                            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script), *args],
                            env=env,
                            stdin_text=stdin_text,
                        )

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
                    self.assertIn(expected_fp, inst.stdout.lower())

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

                    (install_dir / "user-note.txt").write_text("keep", encoding="utf-8")
                    self.assertEqual(run_ps(["-Action", "uninstall", "-Dir", str(install_dir)]).returncode, 0)
                    self.assertTrue((install_dir / "compose.yaml").is_file())
                    self.assertEqual(run_ps(["-Action", "uninstall", "-Dir", str(install_dir), "-Purge"]).returncode, 0)
                    self.assertFalse((install_dir / "compose.yaml").exists())
                    self.assertTrue((install_dir / "user-note.txt").is_file())
            finally:
                subprocess.run(
                    ["docker", "compose", "-p", project, "-f", str(ROOT / "deploy" / "hub" / "compose.release.yaml"), "down", "-v"],
                    env={**os.environ, "CENDELE_BIND": "127.0.0.1", "CENDELE_PORT": str(port), "CENDELE_IMAGE": base_image},
                    capture_output=True,
                )
                subprocess.run(["docker", "volume", "rm", "-f", foreign_vol], capture_output=True)
                subprocess.run(["docker", "rmi", "-f", v2_tag], capture_output=True)


class ReleasePackagingAndDebLifecycle(unittest.TestCase):
    def test_deterministic_release_bundle_and_measure_archives(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cendele-pkg-det-") as tmp:
            tmp_path = Path(tmp)
            out_a = tmp_path / "run-a"
            out_b = tmp_path / "run-b"
            pre_out = tmp_path / "run-pre"
            package_release_dir("v0.1.0", out_a)
            package_release_dir("v0.1.0", out_b)
            package_release_dir("v0.1.1-rc.1", pre_out)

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

install -D -m 0755 /bin/true /usr/local/bin/cendele
install -D -m 0644 /work/stock.service /etc/systemd/system/cendele-agent.service
mkdir -p /etc/systemd/system/multi-user.target.wants
ln -s /etc/systemd/system/cendele-agent.service /etc/systemd/system/multi-user.target.wants/cendele-agent.service
touch /tmp/sc-enabled /tmp/sc-active
: > /tmp/systemctl.log

dpkg --force-depends -i "$deb1"
test -x /usr/bin/cendele
test -f /lib/systemd/system/cendele-agent.service
grep -q "^ExecStart=/usr/bin/cendele agent run$" /lib/systemd/system/cendele-agent.service
test -f /usr/share/doc/cendele-agent/copyright
test -f /usr/share/doc/cendele-agent/curl-COPYING
test -f /usr/share/doc/cendele-agent/curl-version
test -f /usr/share/doc/cendele-agent/nvidia-COPYING
test ! -e /etc/systemd/system/cendele-agent.service
test ! -e /etc/systemd/system/multi-user.target.wants/cendele-agent.service
test ! -e /usr/local/bin/cendele
test -f /var/lib/cendele/.cendele-managed-account
test "$(stat -c %a /var/lib/cendele)" = "700"
test "$(stat -c %a /etc/cendele)" = "755"
grep -q "^daemon-reload$" /tmp/systemctl.log
grep -q "^reenable cendele-agent.service$" /tmp/systemctl.log
grep -q "^restart cendele-agent.service$" /tmp/systemctl.log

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
! grep -q "^restart cendele-agent.service$" /tmp/systemctl.log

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
! getent passwd cendele >/dev/null

install -D -m 0755 /bin/true /usr/local/bin/cendele
printf '[Unit]\nDescription=Custom\n' > /etc/systemd/system/cendele-agent.service
err="$(dpkg --force-depends -i "$deb1" 2>&1)"
test -f /etc/systemd/system/cendele-agent.service
test -f /usr/local/bin/cendele
dpkg -P cendele-agent
rm -f /etc/systemd/system/cendele-agent.service /usr/local/bin/cendele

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
            v1 = tmp_path / "v1"
            v2 = tmp_path / "v2"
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
        target = root / self.path.split("?", 1)[0].lstrip("/")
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
    bad_r = subprocess.run(["/bin/sh", "/work/v1/install-agent.sh", "install",
                            "--release-base", f"http://127.0.0.1:{port}/bad", "--no-apt"],
                           capture_output=True, text=True)
    assert bad_r.returncode == 1, f"Expected tamper rejection: {bad_r.returncode} {bad_r.stderr}"
    assert not pathlib.Path("/usr/bin/cendele").exists()

    ok_deb = subprocess.run(["/bin/sh", "/work/v1/install-agent.sh", "install",
                             "--release-base", f"http://127.0.0.1:{port}/v1"],
                            capture_output=True, text=True)
    assert ok_deb.returncode == 0, f"deb install failed: {ok_deb.stderr}\n{ok_deb.stdout}"
    assert pathlib.Path("/usr/bin/cendele").is_file()
    pathlib.Path("/var/lib/cendele/agent.json").write_text("{\"id\":\"keep\"}\n")

    upg_deb = subprocess.run(["/bin/sh", "/work/v2/install-agent.sh", "upgrade",
                              "--release-base", f"http://127.0.0.1:{port}/v2", "--no-apt"],
                             capture_output=True, text=True)
    assert upg_deb.returncode == 0, f"deb upgrade failed: {upg_deb.stderr}\n{upg_deb.stdout}"
    assert pathlib.Path("/var/lib/cendele/agent.json").read_text() == "{\"id\":\"keep\"}\n"

    un_keep = subprocess.run(["/bin/sh", "/work/v2/install-agent.sh", "uninstall"],
                             capture_output=True, text=True)
    assert un_keep.returncode == 0
    assert pathlib.Path("/var/lib/cendele/agent.json").is_file()

    un_purge = subprocess.run(["/bin/sh", "/work/v2/install-agent.sh", "uninstall", "--purge"],
                              capture_output=True, text=True)
    assert un_purge.returncode == 0
    assert not pathlib.Path("/var/lib/cendele").exists()

    ok_tar = subprocess.run(["/bin/sh", "/work/v1/install-agent.sh", "install",
                             "--method", "tarball",
                             "--release-base", f"http://127.0.0.1:{port}/v1"],
                            capture_output=True, text=True)
    assert ok_tar.returncode == 0, f"tarball install failed: {ok_tar.stderr}\n{ok_tar.stdout}"
    assert pathlib.Path("/usr/local/bin/cendele").is_file()
    assert pathlib.Path("/usr/local/share/doc/cendele-agent/curl-COPYING").is_file()
    assert pathlib.Path("/usr/local/share/doc/cendele-agent/nvidia-COPYING").is_file()

    tar_purge = subprocess.run(["/bin/sh", "/work/v1/install-agent.sh", "uninstall", "--purge"],
                               capture_output=True, text=True)
    assert tar_purge.returncode == 0
    assert not pathlib.Path("/usr/local/bin/cendele").exists()
    assert not pathlib.Path("/var/lib/cendele").exists()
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


class WorkflowContracts(unittest.TestCase):
    def test_ci_and_release_workflow_contracts(self) -> None:
        ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        rel_text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

        try:
            import yaml
        except ImportError:
            yaml = None

        if yaml is not None:
            ci = yaml.safe_load(ci_text)
            rel = yaml.safe_load(rel_text)
            self.assertEqual(ci["permissions"], {"contents": "read"})
            self.assertEqual(set(ci["jobs"].keys()), {"docs-and-static", "windows-scripts", "gate-1"})
            self.assertEqual(ci["jobs"]["windows-scripts"]["runs-on"], "windows-latest")
            self.assertTrue(ci["concurrency"]["cancel-in-progress"])

            self.assertEqual(rel["concurrency"]["cancel-in-progress"], False)
            self.assertEqual(rel["permissions"]["attestations"], "write")
            self.assertEqual(rel["permissions"]["packages"], "write")
            self.assertEqual(rel["permissions"]["contents"], "write")
            self.assertEqual(rel["jobs"]["release"]["needs"], "validate")
            steps = [s.get("name") or s.get("uses", "") for s in rel["jobs"]["release"]["steps"]]
            push_idx = next(i for i, n in enumerate(steps) if "immutable Hub image" in n)
            deb_idx = next(i for i, n in enumerate(steps) if "Verify ARM64 agent .deb" in n)
            attest_idx = next(i for i, n in enumerate(steps) if "Attest release artifacts" in n)
            pub_idx = next(i for i, n in enumerate(steps) if "Publish GitHub Release" in n)
            promote_idx = next(i for i, n in enumerate(steps) if "Promote mutable Hub image aliases" in n)
            self.assertLess(push_idx, deb_idx)
            self.assertLess(deb_idx, attest_idx)
            self.assertLess(attest_idx, pub_idx)
            self.assertLess(pub_idx, promote_idx)
        else:
            self.assertIn("windows-latest", ci_text)
            self.assertIn("actions/attest-build-provenance", rel_text)

        self.assertIn("python3 scripts/check.py all", ci_text)
        self.assertIn("python3 scripts/check.py INST-01", rel_text)
        self.assertIn("scripts/package.py --select-aliases", rel_text)
        self.assertIn("--prerelease", rel_text)
        self.assertIn("SHA256SUMS", rel_text)
        self.assertNotIn("ghcr.io/feanorscodesl/cendele-hub:latest", rel_text)


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
