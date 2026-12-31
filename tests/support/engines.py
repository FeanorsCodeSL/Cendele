import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HUB = "hub.test"
JOURNAL = Path("/tmp/journal")
PROGRAMS = Path("/tmp/engines")
KINDS = {"vllm": "vllm", "sglang": "sglang", "tensorfold": "tensorfold", "llama-server": "llamacpp",
         "ollama": "ollama", "trtllm-serve": "trtllm", "unrelated": "unrelated", "docker-proxy": ""}
OWNERS = {"trtllm": "tensorrt_llm", "ollama": "library", "unrelated": "someone"}
READABLE = {
    "vllm": {"/metrics", "/v1/metrics", "/v1/models"},
    "sglang": {"/v1/loads", "/metrics", "/v1/metrics", "/v1/models"},
    "tensorfold": {"/metrics", "/v1/models"},
    "llamacpp": {"/slots", "/v1/models"},
    "ollama": {"/metrics", "/api/ps"},
    "trtllm": {"/prometheus/metrics", "/v1/models"},
    "unrelated": {"/v1/models", "connection"},
}


class Engines:
    def __init__(self, network: str, *options: str):
        from chromium import IMAGE
        from hub import docker, wait_until

        self.docker = docker
        self.container = docker("run", "-d", "--user", "0:0", "--network", network, *options, "--entrypoint", "python3",
                                "-v", f"{Path(__file__).resolve()}:/engines.py:ro", IMAGE, "-u", "/engines.py", "supervise")
        wait_until(lambda: "ready" in docker("logs", self.container), "Preparing an engine host")

    def run(self, mode: str, *args: str, stdin: str = "") -> str:
        return self.docker("exec", "-i", self.container, "python3", "/engines.py", mode, *args, stdin=stdin)

    def start(self, program: str, port: int, *options: str, **behavior: object) -> None:
        if program == "ollama":
            options = ("--host", "127.0.0.1", *options)
        self.run("start", program, str(port), *options, stdin=json.dumps(behavior))

    def install(self, host: str, user: int, **behavior: object) -> None:
        self.run("start", "ollama", "11434", "--host", host, stdin=json.dumps({**behavior, "user": user}))

    def publish(self, port: int, container: "Engines") -> None:
        for host in ("0.0.0.0", "::"):
            self.run("start", "docker-proxy", str(port), "-proto", "tcp", "-host-ip", host, "-container-ip",
                     container.address(), "-container-port", "8000", stdin="{}")

    def change(self, port: int, host: str = "", **behavior: object) -> None:
        self.run("change", str(port), host, stdin=json.dumps(behavior))

    def stop(self, port: int) -> None:
        self.run("stop", str(port))

    def swap(self, port: int, program: str, *options: str, **behavior: object) -> None:
        self.run("swap", program, str(port), *options, stdin=json.dumps(behavior))

    def address(self) -> str:
        return self.docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", self.container)

    def requests(self) -> list[dict]:
        return [json.loads(row) for row in self.run("journal").splitlines()]

    def remove(self) -> None:
        self.docker("rm", "-fv", self.container)


@contextmanager
def engine_host(network: str, *options: str) -> Iterator[Engines]:
    engines = Engines(network, *options)
    try:
        yield engines
    finally:
        engines.remove()


@contextmanager
def spark_network(hub) -> Iterator[str]:
    import secrets

    from hub import docker

    with ExitStack() as stack:
        network = docker("network", "create", "--internal", "cendele-find-" + secrets.token_hex(8))
        stack.callback(docker, "network", "rm", network)
        docker("network", "connect", "--alias", HUB, network, hub.network)
        stack.callback(docker, "network", "disconnect", network, hub.network)
        yield network


@contextmanager
def reporting_agent(admin, engines: Engines, name: str, directory: Path, bindings: list[dict] | None = None,
                    *, processes: bool = True) -> Iterator:
    from agents import issue_code, native_agent

    with native_agent(engines.container) as agent:
        if processes:
            agent.options.extend(["--pid", "container:" + engines.container])
        if bindings:
            path = directory.resolve() / f"{name.replace(' ', '-')}.json"
            path.write_text(json.dumps({"bindings": bindings}), encoding="utf-8")
            agent.options.extend(["-v", f"{path}:/etc/cendele/agent.json:ro"])
        agent.pair(issue_code(admin, name), admin.hub.issuer_digest(), origin=f"https://{HUB}:8443")
        agent.start()
        yield agent


def forbidden(requests: list[dict]) -> list[dict]:
    return [row for row in requests if row["method"] != "GET" or row["auth"] or row["path"] not in READABLE[row["kind"]]]


def record(entry: dict) -> None:
    descriptor = os.open(JOURNAL, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o666)
    os.write(descriptor, (json.dumps(entry) + "\n").encode())
    os.close(descriptor)


def behavior_file(port: int, host: str = "") -> Path:
    shared = host in ("", "0.0.0.0", "127.0.0.1")
    return Path(f"/tmp/behavior-{port}{'' if shared else '-' + host}.json")


def exposition(prefix: str, values: dict[str, float]) -> str:
    return "".join(f"{prefix}{name} {value}\n" for name, value in values.items())


class Handler(BaseHTTPRequestHandler):
    kind = ""
    started = time.time()
    reads = 0
    lock = threading.Lock()

    def log_message(self, format: str, *args: object) -> None:
        pass

    def behavior(self) -> dict:
        return json.loads(behavior_file(self.server.server_port, self.server.server_address[0]).read_text())

    def body(self, options: dict) -> str | None:
        path, kind, reads = self.path, self.kind, self.reads
        if path in options.get("body", {}):
            return options["body"][path]
        models = options.get("models", ["Acorn-" + kind])
        if path == "/v1/models":
            owner = options.get("owner", OWNERS.get(kind, kind))
            return json.dumps({"object": "list", "data": [{"id": model, "owned_by": owner} for model in models]})
        if kind == "vllm" and path == options.get("metrics", "/metrics"):
            return (f"process_start_time_seconds {self.started}\n" + exposition("vllm:", {
                f'generation_tokens_total{{model_name="{models[0]}",engine="0"}}': options.get("rate", 10) * reads,
                'num_requests_running{engine="0"}': 1, 'num_requests_waiting{engine="0"}': 0,
                'kv_cache_usage_perc{engine="0"}': 0.25}))
        if kind == "sglang" and path == "/v1/loads":
            return json.dumps({"version": options.get("version", "1.0.1"), "process_start_time": self.started,
                               "loads": [{"num_running_reqs": 2, "num_waiting_reqs": 1, "token_usage": 0.5}]})
        if kind == "sglang" and path == options.get("metrics", "/metrics"):
            return exposition("sglang:", {'realtime_tokens_total{mode="decode"}': 20 * reads, "num_running_reqs": 2,
                                          "num_queue_reqs": 1, "token_usage": 0.5})
        if kind == "tensorfold" and path == "/metrics":
            return exposition("tensorfold:", {'scheduler_tokens_total{mode="decode"}': 30 * reads,
                                              "num_requests_running": 3, "num_requests_waiting": 0})
        if kind == "llamacpp" and path == "/slots":
            return json.dumps([{"id": 0, "id_task": 1, "is_processing": True, "next_token": [{"n_decoded": 5 * reads}]},
                               {"id": 1, "is_processing": False, "next_token": []}])
        if kind == "ollama" and path == "/api/ps":
            return json.dumps({"models": [{"name": model} for model in models]})
        if kind == "trtllm" and path == options.get("metrics", "/prometheus/metrics"):
            return exposition("trtllm_", {"generation_tokens_total": 40 * reads, "num_requests_running": 1,
                                          "num_requests_waiting": 0, "kv_cache_utilization": 0.5})
        return None

    def do_GET(self) -> None:
        options = self.behavior()
        record({"port": self.server.server_port, "path": self.path, "method": self.command, "kind": self.kind,
                "auth": bool(self.headers.get("Authorization") or self.headers.get("Cookie")), "pid": os.getpid(),
                "owner": options.get("owner"), "at": time.time()})
        with self.lock:
            if self.path != "/v1/models":
                type(self).reads += 1
            body = self.body(options)
        status = options.get("status", {}).get(self.path, 404 if body is None else 200)
        time.sleep(options.get("delay", {}).get(self.path, 0))
        payload = (body or "refused").encode()
        try:
            self.send_response(status)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    do_POST = do_HEAD = do_PUT = do_DELETE = do_OPTIONS = do_GET


class EngineServer(ThreadingHTTPServer):
    daemon_threads = True

    def get_request(self) -> tuple[socket.socket, tuple]:
        connection, address = super().get_request()
        if Handler.kind == "unrelated":
            record({"port": self.server_port, "path": "connection", "method": "GET", "kind": "unrelated",
                    "auth": False, "at": time.time()})
        return connection, address


def follow_runners(port: int, host: str) -> None:
    running: dict[int, subprocess.Popen] = {}
    while True:
        try:
            wanted = json.loads(behavior_file(port, host).read_text()).get("runners", [])
        except (OSError, ValueError):
            wanted = list(running)
        for gone in set(running) - set(wanted):
            running.pop(gone).kill()
        for runner in set(wanted) - set(running):
            behavior_file(runner).write_text("{}")
            running[runner] = subprocess.Popen(["python3", str(PROGRAMS / "llama-server"), "--host", "127.0.0.1",
                                                "--port", str(runner)], stdout=subprocess.DEVNULL)
        time.sleep(0.1)


def serve_engine(program: str, arguments: list[str]) -> None:
    port = int(arguments[arguments.index("--port") + 1])
    host = arguments[arguments.index("--host") + 1] if "--host" in arguments else "0.0.0.0"
    Handler.kind = KINDS[program]
    server = EngineServer((host, port), Handler)
    if program == "vllm":
        Path("/proc/self/comm").write_text(program)
    if program in ("ollama", "llama-server"):
        signal.signal(signal.SIGCHLD, signal.SIG_IGN)
        threading.Thread(target=follow_runners, args=(port, host), daemon=True).start()
    server.serve_forever()


def forward(arguments: list[str]) -> None:
    options = dict(zip(arguments[::2], arguments[1::2]))
    family = socket.AF_INET6 if ":" in options["-host-ip"] else socket.AF_INET
    listener = socket.create_server((options["-host-ip"], int(options["-host-port"])), family=family)
    Path("/proc/self/comm").write_text("docker-proxy")

    def relay(source: socket.socket, target: socket.socket) -> None:
        while data := source.recv(65536):
            target.sendall(data)
        target.shutdown(socket.SHUT_WR)

    while True:
        client, _ = listener.accept()
        try:
            server = socket.create_connection((options["-container-ip"], int(options["-container-port"])), 5)
        except OSError:
            client.close()
            continue
        for pair in ((client, server), (server, client)):
            threading.Thread(target=relay, args=pair, daemon=True).start()


def listening(port: int, host: str | None = None) -> bool:
    tables, address = ("tcp", "tcp6"), None
    if host is not None:
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        tables = ("tcp6",) if family == socket.AF_INET6 else ("tcp",)
        packed = socket.inet_pton(family, host)
        address = "".join(f"{word:08X}" for word, in struct.iter_unpack("=I", packed))
    for table in tables:
        for line in Path("/proc/net", table).read_text().splitlines()[1:]:
            _, local, _, state, *_ = line.split()
            ip, number = local.split(":")
            if state == "0A" and int(number, 16) == port and (address is None or ip == address):
                return True
    return False


def await_listener(port: int, expected: bool, host: str | None = None) -> None:
    deadline = time.monotonic() + 10
    while listening(port, host) != expected:
        if time.monotonic() > deadline:
            raise TimeoutError(f"Listener {host or '*'}:{port} did not change")
        time.sleep(0.01)


def spawn(program: str, port: int, options: list[str], user: int) -> None:
    if program == "docker-proxy":
        command = ["docker-proxy", "/engines.py", "forward", "-host-port", str(port), *options]
        host = options[options.index("-host-ip") + 1]
    else:
        subcommand = [] if program in ("llama-server", "unrelated") else ["serve"]
        command = ["python3", str(PROGRAMS / program), *subcommand, "--port", str(port), *options]
        host = options[options.index("--host") + 1] if "--host" in options else "0.0.0.0"
    subprocess.Popen(command, executable=sys.executable, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, user=user, group=user)
    await_listener(port, True, host)


def halt(port: int) -> None:
    own = os.stat("/proc/self/net/tcp").st_ino
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            if os.stat(entry / "net/tcp").st_ino != own:
                continue
            words = (entry / "cmdline").read_bytes().decode().split("\0")
        except OSError:
            continue
        if any(word.startswith((str(PROGRAMS), "/engines.py")) for word in words) and str(port) in words \
                and int(entry.name) != os.getpid():
            os.killpg(int(entry.name), signal.SIGKILL)
    await_listener(port, False)


class Link:
    def __init__(self) -> None:
        self.socket = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 0)

    @staticmethod
    def attribute(kind: int, value: bytes) -> bytes:
        return struct.pack("=HH", 4 + len(value), kind) + value + bytes(-len(value) % 4)

    def send(self, kind: int, flags: int, body: bytes) -> None:
        self.socket.send(struct.pack("=IHHII", 16 + len(body), kind, 5 | flags, 1, 0) + body)
        code = struct.unpack("=i", self.socket.recv(65536)[16:20])[0]
        if code:
            raise OSError(-code, os.strerror(-code))

    def create(self, name: str, kind: str, extra: bytes = b"", data: bytes = b"") -> None:
        info = self.attribute(1, kind.encode()) + (self.attribute(2, data) if data else b"")
        self.send(16, 0x600, struct.pack("=BxHiII", 0, 0, 0, 1, 1) + self.attribute(3, name.encode() + b"\0")
                  + extra + self.attribute(18, info))

    def configure(self, name: str, address: str) -> None:
        index, packed = socket.if_nametoindex(name), socket.inet_aton(address)
        self.send(20, 0x600, struct.pack("=BBBBI", socket.AF_INET, 24, 0, 0, index)
                  + self.attribute(2, packed) + self.attribute(1, packed))
        self.send(16, 0, struct.pack("=BxHiII", 0, 0, index, 1, 1))


def bridge(address: str, process: str) -> None:
    link = Link()
    link.create("engines0", "bridge")
    link.configure("engines0", address)
    master = link.attribute(10, struct.pack("=I", socket.if_nametoindex("engines0")))
    peer = (struct.pack("=BxHiII", 0, 0, 0, 0, 0) + link.attribute(3, b"engine\0")
            + link.attribute(19, struct.pack("=I", int(process))))
    link.create("port0", "veth", master, link.attribute(1, peer))


def control(mode: str, arguments: list[str]) -> None:
    if mode == "journal":
        print(JOURNAL.read_text(), end="")
    elif mode == "listeners":
        print(json.dumps([host for host in arguments[1:] if listening(int(arguments[0]), host)]))
    elif mode == "cold-proxy":
        for host in ("127.0.0.1", "::1"):
            with socket.create_connection((host, int(arguments[0])), timeout=5) as client:
                if client.recv(1):
                    raise AssertionError(f"Unexpected data through cold proxy on {host}")
    elif mode == "bridge":
        bridge(*arguments)
    elif mode == "configure":
        Link().configure(*arguments)
    elif mode == "stop":
        halt(int(arguments[0]))
    elif mode == "change":
        file = behavior_file(int(arguments[0]), arguments[1])
        staged = file.with_suffix(".next")
        staged.write_text(sys.stdin.read())
        staged.replace(file)
    else:
        program, port, *options = arguments
        behavior = sys.stdin.read()
        if mode == "swap":
            halt(int(port))
        host = options[options.index("--host") + 1] if "--host" in options else ""
        behavior_file(int(port), host).write_text(behavior)
        spawn(program, int(port), options, json.loads(behavior).get("user", 0))


def main() -> None:
    program = Path(sys.argv[0]).name
    mode, *arguments = sys.argv[1:]
    if program in KINDS:
        serve_engine(program, [mode, *arguments])
    elif mode == "forward":
        forward(arguments)
    elif mode == "supervise":
        signal.signal(signal.SIGCHLD, signal.SIG_IGN)
        JOURNAL.touch()
        JOURNAL.chmod(0o666)
        PROGRAMS.mkdir()
        for name in KINDS:
            (PROGRAMS / name).symlink_to("/engines.py")
        print(f"ready {os.getpid()}")
        threading.Event().wait()
    else:
        control(mode, arguments)


if __name__ == "__main__":
    main()
