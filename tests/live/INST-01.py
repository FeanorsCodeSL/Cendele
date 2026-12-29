import hashlib
import http.server
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from agents import SNAPSHOT, issue_code
from hub import docker, fingerprint, native_arch, wait_until
from web import Client

STORY = "STORY:INST-01"
ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path(".artifacts/INST-01")


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def make_v2_hub_image(base_image: str, tag: str) -> str:
    dockerfile = f'FROM {base_image}\nLABEL org.cendele.live.upgrade="0.2.0"\n'
    subprocess.run(
        ["docker", "build", "-q", "-t", tag, "-"],
        input=dockerfile.encode("utf-8"),
        capture_output=True,
        check=True,
    )
    return docker("image", "inspect", "-f", "{{.Id}}", tag)


def package_release(version: str, out_dir: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "package.py"),
            "--version", version,
            "--out", str(out_dir),
            "--agent-dir", os.environ["CENDELE_EXPORT_AGENT_ARM64"],
            "--measure-amd64-dir", os.environ["CENDELE_EXPORT_MEASURE_AMD64"],
            "--measure-arm64-dir", os.environ["CENDELE_EXPORT_MEASURE_ARM64"],
        ],
        cwd=ROOT,
        check=True,
    )


class InstalledHub:
    def __init__(self, name: str, port: int, password: str, issuer_pem: str):
        self.name = name
        self.port = port
        self.password = password
        self.issuer = issuer_pem
        self.trust = ssl.create_default_context(cadata=issuer_pem)
        self.trust.hostname_checks_common_name = False

    def issuer_digest(self) -> str:
        return fingerprint(ssl.PEM_cert_to_DER_cert(self.issuer))

    def connect(self, name: str | None = None, trust: ssl.SSLContext | None = None) -> ssl.SSLSocket:
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        return (trust or self.trust).wrap_socket(sock, server_hostname=name or self.name)


class LocalReleaseServer:
    def __init__(self, root: Path):
        self.root = root
        self.httpd: http.server.ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port = 0

    def __enter__(self) -> "LocalReleaseServer":
        root = self.root

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                rel = self.path.split("?", 1)[0].lstrip("/")
                if rel.startswith("releases/download/"):
                    parts = rel.split("/", 3)
                    target = root / parts[2] / parts[3] if len(parts) == 4 else root / "__missing__"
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


def run_hub_installer(
    action: str,
    *,
    install_dir: Path,
    project: str,
    port: int,
    image: str,
    release_base: str = "",
    version: str = "v0.1.0",
    name: str = "hub",
    purge: bool = False,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    if os.name == "nt":
        cmd = [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(ROOT / "deploy" / "hub" / "install.ps1"),
            "-Action", action, "-Dir", str(install_dir), "-Project", project,
        ]
        if action == "install":
            cmd.extend([
                "-Name", name, "-Bind", "127.0.0.1", "-Port", str(port),
                "-Version", version, "-Image", image,
                "-ReleaseBase", release_base, "-NoPull",
            ])
        elif action == "upgrade":
            cmd.extend(["-Image", image, "-NoPull"])
        elif action == "uninstall" and purge:
            cmd.append("-Purge")
    else:
        cmd = ["/bin/sh", str(ROOT / "deploy" / "hub" / "install.sh"), action,
               "--dir", str(install_dir), "--project", project]
        if action == "install":
            cmd.extend([
                "--name", name, "--bind", "127.0.0.1", "--port", str(port),
                "--version", version, "--image", image,
                "--release-base", release_base, "--no-pull",
            ])
        elif action == "upgrade":
            cmd.extend(["--image", image, "--no-pull"])
        elif action == "uninstall" and purge:
            cmd.append("--purge")
    return subprocess.run(
        cmd,
        cwd=ROOT,
        input=stdin_text,
        stdin=subprocess.DEVNULL if stdin_text is None else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


def wait_hub_ready(hub: InstalledHub) -> None:
    def ready() -> bool:
        try:
            with hub.connect():
                return True
        except OSError:
            return False

    wait_until(ready, "Waiting for installed Hub HTTPS listener", timeout=30)


def agent_row(admin: Client, name: str) -> dict | None:
    snap = json.loads(admin.request(SNAPSHOT).expect(200).text)
    for row in snap["agents"]:
        if row["name"] == name:
            return row
    return None


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    arch = native_arch()
    hub_v1_image = os.environ[f"CENDELE_HUB_{arch.upper()}"]
    hub_v1_id = docker("image", "inspect", "-f", "{{.Id}}", hub_v1_image)
    hub_v2_tag = f"cendele/hub:live-inst01-v2-{secrets.token_hex(4)}"
    hub_v2_id = make_v2_hub_image(hub_v1_image, hub_v2_tag)
    project = f"cendele-live-inst01-{secrets.token_hex(4)}"
    port = free_loopback_port()
    password = secrets.token_urlsafe(24)
    agent_container = f"cendele-live-deb-{secrets.token_hex(4)}"

    with tempfile.TemporaryDirectory(prefix="cendele-live-inst01-") as tmp:
        tmp_path = Path(tmp)
        rel_root = tmp_path / "releases"
        v1_dir = rel_root / "v0.1.0"
        v2_dir = rel_root / "v0.2.0"
        package_release("v0.1.0", v1_dir)
        package_release("v0.2.0", v2_dir)
        install_dir = tmp_path / "hub-install"

        try:
            with LocalReleaseServer(rel_root) as srv:
                res = run_hub_installer(
                    "install",
                    install_dir=install_dir,
                    project=project,
                    port=port,
                    image=hub_v1_image,
                    release_base=f"http://127.0.0.1:{srv.port}/releases",
                    version="v0.1.0",
                    stdin_text=password + "\n",
                )
                if res.returncode != 0:
                    raise AssertionError(f"Hub install failed: {res.stderr}\n{res.stdout}")

                issuer_pem = (install_dir / "cendele.crt").read_text(encoding="utf-8")
                issuer_fp = fingerprint(ssl.PEM_cert_to_DER_cert(issuer_pem))
                banner = "Cendele Hub installed and started."
                if banner not in res.stdout:
                    raise AssertionError("Hub installer did not print completion banner")
                summary_block = res.stdout.split(banner, 1)[1]
                if not re.search(rf"(?im)^Issuer SHA-256:\s*{re.escape(issuer_fp)}\r?$", summary_block):
                    raise AssertionError("Hub installer summary did not print its own Issuer SHA-256 line matching DER digest")

                bare_cfg = subprocess.run(
                    ["docker", "compose", "config"],
                    cwd=install_dir,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                if not re.search(rf"(?m)^name:\s*{re.escape(project)}\r?$", bare_cfg):
                    raise AssertionError(f"Bare docker compose in install_dir resolved wrong project:\n{bare_cfg}")

                hub = InstalledHub("hub", port, password, issuer_pem)
                wait_hub_ready(hub)

                admin = Client(hub)
                admin.sign_in()
                spark_name = "Spark Release Live"
                code = issue_code(admin, spark_name)

                docker(
                    "run", "-d", "--name", agent_container,
                    "--platform", "linux/arm64",
                    "--network", f"{project}_default",
                    "-v", f"{rel_root}:/releases:ro",
                    "ubuntu:24.04", "sleep", "600",
                )

                docker(
                    "exec", agent_container, "/bin/sh", "-eu", "-c",
                    "rm -f /etc/dpkg/dpkg.cfg.d/excludes && apt-get update -qq "
                    "&& DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "
                    "libssl3t64 curl python3 >/dev/null",
                )

                docker(
                    "exec", "-d", agent_container, "python3", "-m", "http.server",
                    "18080", "--bind", "127.0.0.1", "--directory", "/releases",
                )

                def http_ready() -> bool:
                    check = subprocess.run(
                        ["docker", "exec", agent_container, "curl", "-fsS", "http://127.0.0.1:18080/v0.1.0/SHA256SUMS"],
                        capture_output=True,
                    )
                    return check.returncode == 0

                wait_until(http_ready, "Waiting for container release HTTP server", timeout=20)

                docker(
                    "exec", agent_container, "/bin/sh", "/releases/v0.1.0/install-agent.sh",
                    "install", "--release-base", "http://127.0.0.1:18080/v0.1.0",
                )
                ver_v1 = docker("exec", agent_container, "dpkg-query", "-W", "-f=${Version}", "cendele-agent")
                if ver_v1 != "0.1.0":
                    raise AssertionError(f"Expected installed agent version 0.1.0, got {ver_v1}")
                inode_v1 = docker("exec", agent_container, "stat", "-c", "%i", "/usr/bin/cendele").strip()

                docker(
                    "exec", "-i", agent_container,
                    "su", "-s", "/bin/sh", "cendele", "-c",
                    f"/usr/bin/cendele agent pair --hub https://hub:8443 --fingerprint {issuer_fp}",
                    stdin=code + "\n",
                )

                docker(
                    "exec", "-d", agent_container,
                    "su", "-s", "/bin/sh", "cendele", "-c",
                    "echo $$ > /tmp/agent-v1.pid; exec /usr/bin/cendele agent run >/tmp/agent-v1.log 2>&1",
                )

                wait_until(
                    lambda: subprocess.run(
                        ["docker", "exec", agent_container, "test", "-s", "/tmp/agent-v1.pid"],
                        capture_output=True,
                    ).returncode == 0,
                    "Waiting for v1 agent PID file",
                    timeout=15,
                )
                pid_v1 = docker("exec", agent_container, "cat", "/tmp/agent-v1.pid").strip()
                if not pid_v1.isdigit():
                    raise AssertionError(f"Invalid v1 agent PID: {pid_v1}")

                def has_memory(min_seq: int = 1) -> bool:
                    row = agent_row(admin, spark_name)
                    if not row or not row.get("latest"):
                        return False
                    latest = row["latest"]
                    return (
                        latest.get("sequence", 0) >= min_seq
                        and latest.get("measurements", {}).get("memory_available") is not None
                    )

                wait_until(lambda: has_memory(1), "Waiting for live reading from installed .deb agent", timeout=30)
                before_row = agent_row(admin, spark_name)
                if before_row is None:
                    raise AssertionError("Missing Spark row after pairing")
                agent_id_before = before_row["id"]
                generation_before = before_row["latest"]["generation"]
                seq_before = before_row["latest"]["sequence"]
                mem_before = before_row["latest"]["measurements"]["memory_available"]

                comm_v1 = docker("exec", agent_container, "cat", f"/proc/{pid_v1}/comm").strip()
                if comm_v1 != "cendele":
                    raise AssertionError(f"Expected PID {pid_v1} to be cendele, got {comm_v1}")
                docker("exec", agent_container, "kill", pid_v1)
                wait_until(
                    lambda: subprocess.run(
                        ["docker", "exec", agent_container, "test", "!", "-d", f"/proc/{pid_v1}"],
                        capture_output=True,
                    ).returncode == 0,
                    f"Waiting for original agent PID {pid_v1} to terminate",
                    timeout=15,
                )
                remaining_after_v1 = subprocess.run(
                    ["docker", "exec", agent_container, "/bin/sh", "-c",
                     'for p in /proc/[0-9]*/comm; do if [ "$(cat "$p" 2>/dev/null)" = cendele ]; then basename "$(dirname "$p")"; fi; done'],
                    capture_output=True, text=True, check=True,
                ).stdout.split()
                if remaining_after_v1:
                    raise AssertionError(f"Expected no running cendele processes before Hub upgrade, found {remaining_after_v1}")

                upg = run_hub_installer(
                    "upgrade",
                    install_dir=install_dir,
                    project=project,
                    port=port,
                    image=hub_v2_tag,
                )
                if upg.returncode != 0 or hub_v2_id not in upg.stdout:
                    raise AssertionError(f"Hub upgrade failed: {upg.stderr}\n{upg.stdout}")
                wait_hub_ready(hub)

                admin_after = Client(hub)
                admin_after.sign_in()
                upgraded_idle_row = agent_row(admin_after, spark_name)
                if upgraded_idle_row is None or upgraded_idle_row["id"] != agent_id_before:
                    raise AssertionError("Spark identity missing immediately after Hub upgrade")
                if upgraded_idle_row.get("latest") is not None:
                    raise AssertionError(f"Expected empty live reading on freshly upgraded Hub with agent stopped, got {upgraded_idle_row.get('latest')}")

                docker(
                    "exec", agent_container, "/bin/sh", "/releases/v0.2.0/install-agent.sh",
                    "upgrade", "--release-base", "http://127.0.0.1:18080/v0.2.0", "--no-apt",
                )
                ver_v2 = docker("exec", agent_container, "dpkg-query", "-W", "-f=${Version}", "cendele-agent")
                if ver_v2 != "0.2.0":
                    raise AssertionError(f"Expected upgraded agent version 0.2.0, got {ver_v2}")
                inode_v2 = docker("exec", agent_container, "stat", "-c", "%i", "/usr/bin/cendele").strip()
                if inode_v2 == inode_v1:
                    raise AssertionError(f"Expected dpkg upgrade to replace /usr/bin/cendele inode, still {inode_v2}")

                docker(
                    "exec", "-d", agent_container,
                    "su", "-s", "/bin/sh", "cendele", "-c",
                    "echo $$ > /tmp/agent-v2.pid; exec /usr/bin/cendele agent run >/tmp/agent-v2.log 2>&1",
                )
                wait_until(
                    lambda: subprocess.run(
                        ["docker", "exec", agent_container, "test", "-s", "/tmp/agent-v2.pid"],
                        capture_output=True,
                    ).returncode == 0,
                    "Waiting for v2 agent PID file",
                    timeout=15,
                )
                pid_v2 = docker("exec", agent_container, "cat", "/tmp/agent-v2.pid").strip()
                if not pid_v2.isdigit() or pid_v2 == pid_v1:
                    raise AssertionError(f"Expected distinct v2 agent PID, got v1={pid_v1}, v2={pid_v2}")

                def v2_exec_ready() -> bool:
                    res_comm = subprocess.run(
                        ["docker", "exec", agent_container, "cat", f"/proc/{pid_v2}/comm"],
                        capture_output=True, text=True,
                    )
                    return res_comm.returncode == 0 and res_comm.stdout.strip() == "cendele"

                wait_until(v2_exec_ready, f"Waiting for PID {pid_v2} to exec /usr/bin/cendele", timeout=15)
                cmdline_v2 = subprocess.run(
                    ["docker", "exec", agent_container, "/bin/sh", "-c", f"tr '\\0' ' ' < /proc/{pid_v2}/cmdline"],
                    capture_output=True, text=True, check=True,
                ).stdout.strip()
                if not cmdline_v2.endswith("/usr/bin/cendele agent run"):
                    raise AssertionError(f"Unexpected upgraded agent cmdline: {cmdline_v2!r}")
                running_cendele = subprocess.run(
                    ["docker", "exec", agent_container, "/bin/sh", "-c",
                     'for p in /proc/[0-9]*/comm; do if [ "$(cat "$p" 2>/dev/null)" = cendele ]; then basename "$(dirname "$p")"; fi; done'],
                    capture_output=True, text=True, check=True,
                ).stdout.split()
                if running_cendele != [pid_v2]:
                    raise AssertionError(f"Expected only upgraded agent PID {pid_v2} running, found {running_cendele}")

                def resumed_from_upgraded_agent() -> bool:
                    row = agent_row(admin_after, spark_name)
                    if not row or not row.get("latest"):
                        return False
                    latest = row["latest"]
                    return (
                        latest.get("generation") != generation_before
                        and latest.get("sequence", 0) >= 2
                        and latest.get("measurements", {}).get("memory_available") is not None
                    )

                wait_until(resumed_from_upgraded_agent, "Waiting for fresh readings from upgraded .deb agent", timeout=30)
                after_row = agent_row(admin_after, spark_name)
                if after_row is None or after_row["id"] != agent_id_before:
                    raise AssertionError("Agent identity changed across Hub + agent upgrade")
                generation_after = after_row["latest"]["generation"]
                seq_after = after_row["latest"]["sequence"]
                mem_after = after_row["latest"]["measurements"]["memory_available"]

                docker("exec", agent_container, "kill", pid_v2)
                wait_until(
                    lambda: subprocess.run(
                        ["docker", "exec", agent_container, "test", "!", "-d", f"/proc/{pid_v2}"],
                        capture_output=True,
                    ).returncode == 0,
                    f"Waiting for upgraded agent PID {pid_v2} to terminate",
                    timeout=15,
                )

                docker(
                    "exec", agent_container, "/bin/sh", "/releases/v0.2.0/install-agent.sh", "uninstall",
                )
                docker("exec", agent_container, "test", "-f", "/var/lib/cendele/agent.json")
                docker(
                    "exec", agent_container, "/bin/sh", "/releases/v0.2.0/install-agent.sh", "uninstall", "--purge",
                )
                docker("exec", agent_container, "test", "!", "-e", "/var/lib/cendele")
                docker("exec", agent_container, "test", "!", "-e", "/var/lib/cendele-install")

                un_keep = run_hub_installer("uninstall", install_dir=install_dir, project=project, port=port, image=hub_v2_tag)
                if un_keep.returncode != 0:
                    raise AssertionError(f"Hub uninstall keep failed: {un_keep.stderr}")
                docker("volume", "inspect", f"{project}_state")

                un_purge = run_hub_installer("uninstall", install_dir=install_dir, project=project, port=port, image=hub_v2_tag, purge=True)
                if un_purge.returncode != 0:
                    raise AssertionError(f"Hub uninstall purge failed: {un_purge.stderr}")
                if install_dir.exists():
                    raise AssertionError("Hub purge left empty managed directory behind")

                evidence = {
                    "story": STORY,
                    "host_os": os.name,
                    "hub_platform": f"linux/{arch}",
                    "agent_platform": "linux/arm64",
                    "hub_image_v1": hub_v1_id,
                    "hub_image_v2": hub_v2_id,
                    "issuer_sha256": issuer_fp,
                    "agent_version_v1": ver_v1,
                    "agent_version_v2": ver_v2,
                    "agent_pid_v1": int(pid_v1),
                    "agent_pid_v2": int(pid_v2),
                    "agent_inode_v1": inode_v1,
                    "agent_inode_v2": inode_v2,
                    "agent_cmdline_v2": cmdline_v2,
                    "agent_id": agent_id_before,
                    "same_identity_after_upgrade": after_row["id"] == agent_id_before,
                    "generation_before_upgrade": generation_before,
                    "generation_after_upgrade": generation_after,
                    "sequence_before_upgrade": seq_before,
                    "sequence_after_upgrade": seq_after,
                    "memory_available_before": mem_before,
                    "memory_available_after": mem_after,
                    "release_sha256sums_sha256": hashlib.sha256((v1_dir / "SHA256SUMS").read_bytes()).hexdigest(),
                    "environment": "Local Docker production images (TESTING=0) with ARM64 ubuntu:24.04 .deb container",
                    "pending": "Physical DGX Spark systemd boot enablement and live GitHub Release publication",
                }
                (OUTPUT / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
                print(json.dumps(evidence))
        finally:
            subprocess.run(["docker", "rm", "-fv", agent_container], capture_output=True)
            subprocess.run(
                ["docker", "compose", "-p", project, "-f", str(ROOT / "deploy" / "hub" / "compose.release.yaml"), "down"],
                env={**os.environ, "CENDELE_BIND": "127.0.0.1", "CENDELE_PORT": str(port), "CENDELE_IMAGE": hub_v1_image},
                capture_output=True,
            )
            subprocess.run(["docker", "volume", "rm", "-f", f"{project}_state"], capture_output=True)
            subprocess.run(["docker", "rmi", "-f", hub_v2_tag], capture_output=True)


if __name__ == "__main__":
    main()
