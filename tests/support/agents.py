import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable, Iterator

from hub import Hub, docker, wait_until
from web import Client, Reply

NEW_SPARK = "/sparks/new"
SNAPSHOT = "/api/v1/snapshot"
PAIR = "/api/v1/pair"
SESSION = "/api/v1/session"
REPORTS = "/api/v1/reports"
ORIGIN = "https://localhost:8443"


@dataclass(frozen=True)
class Credential:
    id: str
    token: str = field(repr=False)

    def session(self, hub: Hub) -> str:
        reply = api(hub, SESSION, {}, self.token).expect(201)
        generation = json.loads(reply.text)["generation"]
        if not re.fullmatch("[0-9a-f]{64}", generation):
            raise AssertionError("Invalid session generation")
        return generation

    def send(self, hub: Hub, observation: dict | bytes) -> Reply:
        return api(hub, REPORTS, observation, self.token)


class NativeAgent:
    def __init__(self, network: str, volume: str):
        self.image = os.environ["CENDELE_AGENT"]
        self.volume = volume
        self.options = ["--network", f"container:{network}", "-v", f"{volume}:/var/lib/cendele"]
        self.container = ""

    def pair(self, code: str, fingerprint: str, *, origin: str = ORIGIN, reject: bool = False) -> str:
        container = docker("create", "-i", *self.options, self.image, "agent", "pair",
                           "--hub", origin, "--fingerprint", fingerprint)
        try:
            docker("start", "-ai", container, stdin=code + "\n", reject=reject)
            output = docker("logs", container)
            if code in output:
                raise AssertionError("Pairing code exposed by CLI")
            return output
        finally:
            docker("rm", "-fv", container)

    def start(self) -> None:
        if self.container:
            raise RuntimeError("Agent already started")
        self.container = docker("run", "-d", *self.options, self.image, "agent", "run")

    def logs(self) -> str:
        return docker("logs", self.container)

    def stop(self) -> None:
        if self.container:
            docker("rm", "-fv", self.container)
            self.container = ""


@contextmanager
def native_agent(network: str) -> Iterator[NativeAgent]:
    volume = docker("volume", "create")
    try:
        agent = NativeAgent(network, volume)
        try:
            yield agent
        finally:
            agent.stop()
    finally:
        docker("volume", "rm", volume)


def issue_code(admin: Client, name: str, replace: str = "") -> str:
    fields = {"name": name, "csrf": admin.request(NEW_SPARK).expect(200).csrf()}
    if replace:
        fields["replace"] = replace
    reply = admin.request(NEW_SPARK, fields).expect(200)
    require_private(reply)
    code = re.search(r'<code id="pair-code">([0-9a-f]{32})</code>', reply.text)
    pin = re.search(r'<code id="fingerprint">([0-9a-f]{64})</code>', reply.text)
    if not code or not pin or pin[1] != admin.hub.issuer_digest():
        raise AssertionError("Add Spark did not return a code and the console issuer fingerprint")
    return code[1]


def api(hub: Hub, path: str, body: dict | bytes, token: str = "") -> Reply:
    payload = body if isinstance(body, bytes) else json.dumps(body).encode()
    return Client(hub).request(path, payload, token=token)


def pair(hub: Hub, code: str) -> Credential:
    reply = api(hub, PAIR, {"code": code}).expect(201)
    require_private(reply)
    data = json.loads(reply.text)
    if not all(re.fullmatch("[0-9a-f]{64}", data[key]) for key in ("id", "token")):
        raise AssertionError("Pairing did not return an ID and credential")
    return Credential(data["id"], data["token"])


def report(generation: str, sequence: int, *, tick: int | None = None,
           timestamp: int | None = None, measurements: dict | None = None,
           services: list | None = None, peers: list | None = None) -> dict:
    tick = sequence if tick is None else tick
    return {
        "version": 1,
        "generation": generation,
        "sequence": sequence,
        "tick": tick,
        "timestamp": 1_800_000_000 + tick if timestamp is None else timestamp,
        "measurements": ({"memory_available": 3 << 30, "memory_total": 8 << 30}
                         if measurements is None else measurements),
        "services": [] if services is None else services,
        "peers": [] if peers is None else peers,
    }


def snapshot(admin: Client) -> dict:
    reply = admin.request(SNAPSHOT).expect(200)
    require_private(reply)
    return json.loads(reply.text)


def readings(read_snapshot: Callable[[], dict], names: list[str], previous: dict | None = None,
             restarted: str | None = None) -> dict:
    current = {}

    def ready() -> bool:
        rows = read_snapshot()["agents"]
        if len(rows) != len(names) or {row["name"] for row in rows} != set(names):
            raise AssertionError("Unexpected names or duplicates in Spark roster")
        current.update({row["name"]: row for row in rows})
        for name, row in current.items():
            latest = row["latest"]
            if latest is None:
                return False
            memory = latest["measurements"]
            if not 0 <= memory["memory_available"] <= memory["memory_total"] or memory["memory_total"] == 0:
                raise AssertionError("Invalid available or total memory")
            if previous:
                before = previous[name]["latest"]
                if row["id"] != previous[name]["id"]:
                    raise AssertionError("Agent identity changed")
                if latest["generation"] == before["generation"]:
                    if name == restarted or latest["sequence"] <= before["sequence"]:
                        return False
        return True

    wait_until(ready, "Waiting for a fresh reading from every paired agent")
    return current


def require_private(reply: Reply) -> None:
    if "no-store" not in reply.headers.get("Cache-Control", "").lower():
        raise AssertionError("Private response permits caching")
