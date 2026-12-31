import hashlib
import os
import queue
import secrets
import socket
import ssl
import subprocess
import threading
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


class DatabaseLock:
    def __init__(self, holder: subprocess.Popen[str], name: str, out: queue.Queue[str]):
        self._holder = holder
        self._name = name
        self._out = out
        self._released = False

    def wait_for_contention(self, timeout: float = 10) -> None:
        try:
            line = self._out.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError("The Hub did not enter the SQLite busy handler") from exc
        if line != "waiting":
            raise RuntimeError(f"Unexpected SQLite waiter output: {line!r}")

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        if self._holder.stdin:
            try:
                self._holder.stdin.write("release\n")
                self._holder.stdin.flush()
                self._holder.stdin.close()
            except OSError:
                pass
        try:
            line = self._out.get(timeout=15)
            if line == "waiting":
                line = self._out.get(timeout=15)
        except queue.Empty as exc:
            raise TimeoutError("Timed out waiting for SQLite lock release") from exc
        if line != "released":
            raise RuntimeError(f"Unexpected SQLite lock release output: {line!r}")


@contextmanager
def hold_database_lock(hub: Hub, mode: str, *, minimum_wait: float = 0) -> Iterator[DatabaseLock]:
    from chromium import IMAGE

    if mode not in ("IMMEDIATE", "EXCLUSIVE"):
        raise ValueError(f"Unsupported SQLite lock mode: {mode}")
    name = f"cendele-lock-{secrets.token_hex(6)}"
    script = """
import select
import sqlite3
import sys
import time
from pathlib import Path

conn = sqlite3.connect('/data/hub.db', isolation_level=None)
marker = Path('/data/hub.db.waiting')
tick = Path('/data/hub.db.tick')
marker.touch(exist_ok=False)
try:
    if sys.argv[3] == 'synchronize':
        tick.touch(exist_ok=False)
        deadline = time.monotonic() + 5
        while tick.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError('Hub did not pause scheduled maintenance')
            time.sleep(0.01)
    conn.execute('BEGIN ' + sys.argv[1])
    print('locked', flush=True)
    while marker.exists():
        if select.select([sys.stdin], [], [], 0.005)[0]:
            break
    else:
        print('waiting', flush=True)
        time.sleep(float(sys.argv[2]))
    sys.stdin.readline()
finally:
    conn.close()
    marker.unlink(missing_ok=True)
    tick.unlink(missing_ok=True)
print('released', flush=True)
"""
    with subprocess.Popen(
        [
            "docker", "run", "--rm", "-i", "--name", name, "--network", "none",
            "-v", f"{hub.volume}:/data",
            "--user", hub.shell("id -u"),
            "--entrypoint", "python3", IMAGE, "-u", "-c", script, mode, str(minimum_wait),
            "synchronize" if mode == "EXCLUSIVE" and hub.server else "direct",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    ) as holder:
        lines: queue.Queue[str] = queue.Queue()

        def pump() -> None:
            if holder.stdout:
                for raw in holder.stdout:
                    lines.put(raw.strip())
            lines.put("")

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        lock = DatabaseLock(holder, name, lines)
        acquired = False
        try:
            try:
                first = lines.get(timeout=15)
            except queue.Empty as exc:
                subprocess.run(["docker", "rm", "-fv", name], capture_output=True)
                raise TimeoutError(f"Timed out waiting to acquire SQLite {mode} lock") from exc
            if first != "locked":
                detail = holder.stderr.read().strip() if holder.stderr else ""
                raise RuntimeError(f"Could not acquire SQLite {mode} lock: {detail}")
            acquired = True
            yield lock
        finally:
            try:
                if acquired and not lock._released:
                    lock.release()
                elif holder.stdin and not holder.stdin.closed:
                    holder.stdin.close()
                holder.wait(timeout=15)
            except (TimeoutError, subprocess.TimeoutExpired):
                subprocess.run(["docker", "rm", "-fv", name], capture_output=True)
                holder.kill()
                holder.wait()
                if acquired:
                    raise
            if acquired and holder.returncode != 0:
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
