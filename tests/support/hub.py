import hashlib
import os
import secrets
import socket
import ssl
import subprocess
import time
from contextlib import contextmanager
from typing import Callable, Iterator


def docker(*args: str, stdin: str = "", reject: bool = False) -> str:
    result = subprocess.run(
        ["docker", *args], input=stdin, capture_output=True, text=True, encoding="utf-8"
    )
    if reject:
        if result.returncode not in range(1, 125):
            raise AssertionError(f"Expected Hub command rejection, got exit {result.returncode}")
    elif result.returncode:
        detail = result.stderr if not stdin else "input withheld"
        raise RuntimeError(f"docker {args[0]} failed with exit {result.returncode}: {detail}")
    if args[0] == "logs":
        return result.stdout + result.stderr
    return result.stdout.strip()


def native_arch() -> str:
    return docker("version", "--format", "{{.Server.Arch}}")


def fingerprint(der: bytes) -> str:
    return hashlib.sha256(der).hexdigest()


def wait_until(check: Callable[[], bool], description: str, timeout: int = 15) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() >= deadline:
            raise TimeoutError(description)
        time.sleep(0.1)


class Hub:
    def __init__(self, arch: str, volume: str):
        self.arch = arch
        self.image = os.environ[f"CENDELE_HUB_{arch.upper()}"]
        self.volume = volume
        self.password = secrets.token_urlsafe(27)
        self.server = ""
        self.name = "localhost"
        self.common = ["--platform", f"linux/{arch}", "-v", f"{volume}:/data"]
        if docker("image", "inspect", "-f", "{{.Architecture}}", self.image) != arch:
            raise AssertionError(f"Expected {arch} Hub image")

    def console(self, *args: str, stdin: str = "", reject: bool = False,
                options: tuple[str, ...] = ()) -> str:
        return docker("run", "--rm", "-i", *self.common, *options, self.image,
                      *args, stdin=stdin, reject=reject)

    def shell(self, command: str) -> str:
        return self.console("-ec", command, options=("--entrypoint", "/bin/sh"))

    def init(self, name: str = "localhost", now: int | None = None) -> None:
        self.name = name
        options = ("-e", f"CENDELE_TEST_TIME={now}") if now is not None else ()
        output = self.console("hub", "init", "--name", name,
                              stdin=self.password + "\n", options=options)
        self.issuer = self.shell("cat /data/issuer.crt")
        self.trust = ssl.create_default_context(cadata=self.issuer)
        self.trust.hostname_checks_common_name = False
        if self.issuer_digest() not in output.lower().replace(":", "") or "/data/issuer.crt" not in output:
            raise AssertionError("Setup did not identify the exported issuer and its DER fingerprint")
        if self.password in output or "PRIVATE KEY" in output:
            raise AssertionError("Setup exposed private credentials")

    def issuer_digest(self) -> str:
        return fingerprint(ssl.PEM_cert_to_DER_cert(self.issuer))

    def expect_refused_start(self) -> None:
        self.server = docker("run", "-d", *self.common, self.image, "hub", "serve")
        wait_until(lambda: docker("inspect", "-f", "{{.State.Status}}", self.server) == "exited",
                   "Hub did not reject invalid state")
        code = int(docker("inspect", "-f", "{{.State.ExitCode}}", self.server))
        if code not in range(1, 125):
            raise AssertionError(f"Expected clean refusal, got exit {code}")
        self.stop()

    def start(self, network: str = "", now: int | None = None, fail_renew: bool = False) -> None:
        if self.server:
            raise RuntimeError("Hub already started")
        options = ["--network", f"container:{network}"] if network else ["-p", "127.0.0.1::8443"]
        if now is not None:
            options.extend(["-e", f"CENDELE_TEST_TIME={now}"])
        if fail_renew:
            options.extend(["-e", "CENDELE_TEST_FAIL_RENEW=1"])
        self.server = docker("run", "-d", *self.common, *options, self.image, "hub", "serve")
        self.network = network or self.server
        self.wait_ready()

    def wait_ready(self) -> None:
        self.port = int(docker("port", self.network, "8443/tcp").rsplit(":", 1)[1])

        def ready() -> bool:
            try:
                with self.connect():
                    return True
            except ssl.SSLCertVerificationError:
                raise
            except OSError:
                if docker("inspect", "-f", "{{.State.Running}}", self.server) != "true":
                    raise RuntimeError("Hub stopped before verified HTTPS was ready")
                return False

        wait_until(ready, "Waiting for verified HTTPS")

    def connect(self, name: str | None = None, trust: ssl.SSLContext | None = None) -> ssl.SSLSocket:
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        return (trust or self.trust).wrap_socket(sock, server_hostname=name or self.name)

    def leaf_digest(self) -> str:
        with self.connect() as connection:
            return fingerprint(connection.getpeercert(binary_form=True))

    def renew(self) -> str:
        before = self.leaf_digest()
        self.console("hub", "renew")
        wait_until(lambda: self.leaf_digest() != before, "Serving the renewed certificate")
        return self.leaf_digest()

    def set_time(self, now: int) -> None:
        docker("exec", self.server, "sh", "-ec",
               f"echo {now} >/tmp/new-time && mv /tmp/new-time /tmp/cendele-time")

    def restart(self) -> None:
        docker("restart", "-t", "1", self.server)
        self.wait_ready()

    def logs(self) -> str:
        return docker("logs", self.server)

    def stop(self) -> None:
        if self.server:
            docker("rm", "-fv", self.server)
            self.server = ""


@contextmanager
def hold_database_lock(hub: Hub, mode: str, seconds: float = 0.6) -> Iterator[None]:
    from chromium import IMAGE

    if mode not in ("IMMEDIATE", "EXCLUSIVE"):
        raise ValueError(f"Unsupported SQLite lock mode: {mode}")
    script = (
        "import sqlite3, time; "
        "conn = sqlite3.connect('/data/hub.db', isolation_level=None); "
        f"conn.execute('BEGIN {mode}'); "
        "print('locked', flush=True); "
        f"time.sleep({seconds!r}); "
        "conn.execute('ROLLBACK'); "
        "conn.close()"
    )
    with subprocess.Popen(
        [
            "docker", "run", "--rm", "--network", "none",
            "-v", f"{hub.volume}:/data",
            "--user", hub.shell("id -u"),
            "--entrypoint", "python3", IMAGE, "-u", "-c", script,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    ) as holder:
        try:
            line = holder.stdout.readline().strip() if holder.stdout else ""
            if line != "locked":
                detail = holder.stderr.read().strip() if holder.stderr else ""
                raise RuntimeError(f"Could not acquire SQLite {mode} lock: {detail}")
            yield
        finally:
            try:
                holder.wait(timeout=15)
            except subprocess.TimeoutExpired:
                holder.kill()
                holder.wait()
                raise
            if holder.returncode != 0:
                detail = holder.stderr.read().strip() if holder.stderr else ""
                raise RuntimeError(f"SQLite lock holder exited {holder.returncode}: {detail}")


@contextmanager
def installation(arch: str) -> Iterator[Hub]:
    volume = docker("volume", "create")
    try:
        hub = Hub(arch, volume)
        try:
            yield hub
        finally:
            hub.stop()
    finally:
        docker("volume", "rm", volume)
