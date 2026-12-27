import json
import socket
import time
import unittest
from http.client import HTTPSConnection
from urllib.parse import urlencode

from agents import REPORTS, SNAPSHOT, Credential, issue_code, pair, report, require_private
from chromium import Browser, chromium
from hub import Hub, installation, native_arch
from web import Client, Reply


class Channel:
    def __init__(self, client: Client):
        hub = client.hub
        self.connection = HTTPSConnection(hub.name, hub.port, context=hub.trust, timeout=5)
        self.connection.sock = hub.connect()
        self.headers = {"Host": f"{hub.name}:{hub.port}"}
        if client.cookies:
            self.headers["Cookie"] = client.cookies.output(attrs=[], header="", sep="; ").strip()

    def close(self) -> None:
        self.connection.close()

    def receive(self, expected: int) -> Reply:
        response = self.connection.getresponse()
        reply = Reply(response.status, response.headers, response.read().decode()).expect(expected)
        require_private(reply)
        return reply

    def snapshot(self, ms: int, cursor: str = "") -> dict:
        parameters = {"history_ms": ms, "cursor": cursor}
        self.connection.request("GET", SNAPSHOT + "?" + urlencode(parameters), headers=self.headers)
        return json.loads(self.receive(200).text)

    def stall(self) -> None:
        self.connection.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
        self.connection.request("GET", SNAPSHOT, headers=self.headers)

    def send(self, ms: int, credential: Credential, observation: dict, expected: int = 204) -> None:
        headers = {**self.headers, "Content-Type": "application/json",
                   "Authorization": "Bearer " + credential.token}
        self.connection.request("POST", f"{REPORTS}?history_ms={ms}", json.dumps(observation).encode(), headers)
        self.receive(expected)


def row(snapshot: dict, name: str) -> dict:
    match, = [agent for agent in snapshot["agents"] if agent["name"] == name]
    return match


def connection(browser: Browser, offline: bool) -> None:
    browser.command("/goog/cdp/execute", {"cmd": "Network.enable", "params": {}})
    browser.command("/goog/cdp/execute", {
        "cmd": "Network.setBlockedURLs",
        "params": {"urls": ["*/api/v1/snapshot*"] if offline else []},
    })


class HistoryCase(unittest.TestCase):
    hub: Hub
    admin: Client
    with_browser = False
    browser: Browser

    @classmethod
    def setUpClass(cls) -> None:
        cls.hub = cls.enterClassContext(installation(native_arch()))
        cls.hub.init()
        network = ""
        if cls.with_browser:
            cls.browser = cls.enterClassContext(chromium(cls.hub.issuer))
            network = cls.browser.container
        cls.hub.start(network=network, now=int(time.time()))
        cls.addClassCleanup(cls.hub.stop)
        cls.admin = Client(cls.hub)
        cls.admin.sign_in()

    def setUp(self) -> None:
        self.agent = self.register(self.id().split(".")[-1])
        self.generation = self.agent.session(self.hub)
        self.sender = self.channel(Client(self.hub))
        self.viewer = self.channel(self.admin)
        self.start = (self.viewer.snapshot(0)["now"] + 1000) * 1000

    def channel(self, client: Client) -> Channel:
        channel = Channel(client)
        self.addCleanup(channel.close)
        return channel

    def register(self, name: str) -> Credential:
        return pair(self.hub, issue_code(self.admin, name))

    def observe(self, sequence: int, elapsed: int, *, expected: int = 204, **fields: object) -> None:
        self.sender.send(self.start + elapsed, self.agent, report(self.generation, sequence, **fields), expected)

    def agent_row(self, snapshot: dict) -> dict:
        result, = [agent for agent in snapshot["agents"] if agent["id"] == self.agent.id]
        return result

    def at(self, elapsed: int, cursor: str = "") -> dict:
        return self.agent_row(self.viewer.snapshot(self.start + elapsed, cursor))
