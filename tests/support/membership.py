import json
import secrets
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from agents import NativeAgent, issue_code, native_agent
from chromium import IMAGE, Browser
from hub import Hub, docker, wait_until
from web import Client

OUTPUT = Path(".artifacts/GROUP-01")
HOST = "hub.test"
ORIGIN = f"https://{HOST}:8443"
HEAD = "Orion"
NORTH = "Lyra"
SOUTH = "Vega"
SHARED_PORT = 29501
ONE_SIDED_PORT = 29502
LISTENER = f"""
import socket
import threading
listeners = [socket.create_server(("", port)) for port in ({SHARED_PORT}, {ONE_SIDED_PORT})]
print("ready")
connections = [sock.accept() for sock in listeners]
threading.Event().wait()
"""
WORKER = """
import socket
import sys
import threading
from pathlib import Path
Path("/proc/self/comm").write_text("VLLM::Worker_TP")
connection = socket.create_connection((sys.argv[1], int(sys.argv[2])), 5)
print("ready")
threading.Event().wait()
"""


def sign_in(browser: Browser, hub: Hub) -> None:
    browser.command("/url", {"url": ORIGIN + "/"})
    if browser.command("/url") != ORIGIN + "/login" or not browser.visible("Sign in"):
        raise AssertionError("Expected the protected overview to request sign-in")
    browser.command(browser.element('input[type="password"]') + "/value", {"text": hub.password})
    browser.click('form[action="/login"] button')
    wait_until(lambda: browser.visible("Sign out"), "Waiting for the signed-in dashboard")


def start_agent(agent: NativeAgent, admin: Client, name: str) -> None:
    agent.pair(issue_code(admin, name), admin.hub.issuer_digest(), origin=ORIGIN)
    agent.start()


@contextmanager
def coordination(hub: Hub) -> Iterator[str]:
    with ExitStack() as stack:
        network = docker("network", "create", "--internal", "cendele-group-" + secrets.token_hex(8))
        stack.callback(docker, "network", "rm", network)
        docker("network", "connect", "--alias", HOST, network, hub.network)
        stack.callback(docker, "network", "disconnect", network, hub.network)
        stack.enter_context(_process("container:" + hub.network, LISTENER))
        yield network


@contextmanager
def worker(network: str, admin: Client, name: str, port: int) -> Iterator[None]:
    with (TemporaryDirectory(dir=OUTPUT) as directory, _process(network, WORKER, HOST, str(port)) as process,
          native_agent(process) as agent):
        agent.options.extend(["--pid", "container:" + process])
        if port != SHARED_PORT:
            config = Path(directory).resolve() / "agent.json"
            config.write_text(json.dumps({"coordination_port": port}), encoding="utf-8")
            agent.options.extend(["-v", f"{config}:/etc/cendele/agent.json:ro"])
        start_agent(agent, admin, name)
        yield


@contextmanager
def _process(network: str, script: str, *args: str) -> Iterator[str]:
    container = docker("run", "-d", "--network", network, "--entrypoint", "python3",
                       IMAGE, "-u", "-c", script, *args)
    try:
        wait_until(lambda: docker("logs", container).strip() == "ready", "Preparing a local coordination socket")
        yield container
    finally:
        docker("rm", "-fv", container)
