import json
import threading
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agents import NativeAgent
    from hub import Hub

OUTPUT = Path(".artifacts/FIND-01")
PRIMARY = "127.0.0.1:8000"
ADDITIONAL = "127.0.0.1:8100"
HOST = "Model host"
OPTIONS = Path("/tmp/discovery-options.json")


class Service:
    def __init__(self, container: str):
        self.container = container

    def change(self, model: str, *aliases: str, inventory: str = "ok", metrics: str = "ok") -> None:
        from hub import docker

        settings = {"model": model, "aliases": aliases, "inventory": inventory, "metrics": metrics}
        docker("exec", "-i", self.container, "python3", "-c",
               "import os,sys; open('/tmp/next', 'w').write(sys.stdin.read()); "
               f"os.replace('/tmp/next', '{OPTIONS.as_posix()}')", stdin=json.dumps(settings))

    def requests(self) -> list[dict]:
        from hub import docker

        return [json.loads(row) for row in docker("logs", self.container).splitlines() if row != "ready"]

    def stop(self) -> None:
        from hub import docker

        if self.container:
            docker("rm", "-fv", self.container)
            self.container = ""


@contextmanager
def local_service(hub: "Hub") -> Iterator[Service]:
    from chromium import IMAGE
    from hub import docker, wait_until

    container = docker("run", "-d", "--network", "container:" + hub.network, "--entrypoint", "python3",
                       "-v", f"{Path(__file__).resolve()}:/discovery.py:ro", IMAGE, "-u", "/discovery.py")
    service = Service(container)
    try:
        wait_until(lambda: "ready" in docker("logs", container), "Waiting for loopback fixtures")
        yield service
    finally:
        service.stop()


@contextmanager
def configured_agent(network: str) -> Iterator["NativeAgent"]:
    import tempfile

    from agents import native_agent

    config = {
        "bindings": [
            {"ip": "127.0.0.1", "port": 8000},
            {"ip": "::ffff:127.0.0.1", "port": 8000},
            {"ip": "127.0.0.1", "port": 8100},
            {"ip": "localhost", "port": 8101},
            {"ip": "127.0.0.2", "port": 8101},
            {"ip": "127.0.0.1", "port": 8102},
        ],
        "coordination_port": 8102,
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT) as directory, native_agent(network) as agent:
        path = Path(directory).resolve() / "agent.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        agent.options.extend(["-v", f"{path}:/etc/cendele/agent.json:ro"])
        yield agent


class WorkerConnection:
    def __init__(self, process: str, peer: dict):
        self.process = process
        self.peer = peer

    def unrelated_reads(self) -> int:
        from hub import docker

        return docker("logs", self.process).splitlines().count("scan")

    def withdraw_worker(self) -> None:
        from hub import docker

        docker("kill", "--signal=USR1", self.process)


@contextmanager
def worker_connection(hub: "Hub", agent: "NativeAgent") -> Iterator[WorkerConnection]:
    import secrets

    from chromium import IMAGE
    from hub import docker, wait_until

    listener = """
import socket
import threading
sock = socket.socket()
sock.bind(("0.0.0.0", 8102))
sock.listen(1)
print("ready")
connection, _ = sock.accept()
threading.Event().wait()
"""
    worker = """
import ctypes
import os
import signal
import socket
import sys
from pathlib import Path
name = Path("/proc/self/comm")
name.write_text("VLLM::Worker_TP")
signal.signal(signal.SIGUSR1, lambda *_: name.write_text("idle"))
libc = ctypes.CDLL(None)
events = libc.inotify_init()
if events < 0 or libc.inotify_add_watch(events, b"/proc/1/root/proc/1/comm", 0x20) < 0:
    raise RuntimeError("Cannot watch the unrelated process name")
sock = socket.create_connection((sys.argv[1], 8102), 3)
print(*sock.getsockname())
while os.read(events, 4096):
    print("scan")
"""
    with ExitStack() as stack:
        network = docker("network", "create", "--internal", "cendele-peer-" + secrets.token_hex(8))
        stack.callback(docker, "network", "rm", network)
        docker("network", "connect", network, hub.network)
        stack.callback(docker, "network", "disconnect", network, hub.network)
        head = docker("run", "-d", "--network", network, "--entrypoint", "python3", IMAGE, "-u", "-c", listener)
        stack.callback(docker, "rm", "-fv", head)
        wait_until(lambda: docker("logs", head).strip() == "ready", "Preparing the local coordination fixture")
        remote = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", head)
        process = docker("run", "-d", "--user", "10501:10501", "--network", "container:" + hub.network, "--pid",
                         "container:" + agent.container, "--entrypoint", "python3", IMAGE, "-u", "-c", worker, remote)
        stack.callback(docker, "rm", "-fv", process)
        wait_until(lambda: bool(docker("logs", process)), "Opening the isolated test connection")
        local, port = docker("logs", process).splitlines()[0].split()
        yield WorkerConnection(process, {"local_ip": local, "local_port": int(port), "remote_ip": remote,
                                         "remote_port": 8102, "worker": True, "kind": "vllm"})


def primary(reading: dict) -> dict:
    return next((service for service in reading["services"] if service["endpoint"] == PRIMARY), {})


class Handler(BaseHTTPRequestHandler):
    journal = threading.Lock()

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        options = json.loads(OPTIONS.read_text()) if OPTIONS.exists() else {}
        port = self.server.server_port
        if port != 8000:
            options = {"model": "Independent"}
        model = options.get("model", "Original")
        with self.journal:
            print(json.dumps({"port": port, "path": self.path, "model": model,
                              "auth": bool(self.headers.get("Authorization") or self.headers.get("Cookie"))}))
        if self.path == "/metrics":
            outcome = options.get("metrics", "ok")
            body = (
                "process_start_time_seconds 1.8e+09\n"
                f'vllm:generation_tokens_total{{model_name="{model}",engine="0"}} 42.0\n'
                'vllm:num_requests_running{engine="0"} 1\n'
                'vllm:num_requests_waiting{engine="0"} 0\n'
                'vllm:kv_cache_usage_perc{engine="0"} 0.125\n'
                'vllm:time_to_first_token_seconds_count{engine="0"} 24\n'
                'vllm:time_to_first_token_seconds_bucket{le="0.5",engine="0"} 21\n'
                'vllm:time_to_first_token_seconds_bucket{le="+Inf",engine="0"} 24\n'
                'unused_series{prompt="private"} 100\n'
            )
        else:
            outcome = options.get("inventory", "ok")
            names = [model, *options.get("aliases", []), "/private/path", "sk-private", "hf_private"]
            body = json.dumps({"data": [{"id": name, "root": "private-root", "owned_by": "vllm"} for name in names]})
        if outcome == "slow":
            time.sleep(1)
        if outcome == "large":
            body += " " * 262145
        if outcome == "broken":
            body = '{"data":[{"id":"private"}]'
        payload = body.encode()
        self.send_response({"deny": 403, "redirect": 302}.get(outcome, 200))
        if outcome == "redirect":
            self.send_header("Location", "http://127.0.0.1:8101/blocked")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    for address in [("127.0.0.1", 8000), ("127.0.0.1", 8100),
                    ("127.0.0.1", 8101), ("127.0.0.2", 8101), ("127.0.0.1", 8102)]:
        server = ThreadingHTTPServer(address, Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print("ready")
    threading.Event().wait()
