from collections.abc import Callable
import ipaddress
import json
import secrets
import tempfile
from pathlib import Path
from unittest import TestCase

from agents import issue_code, native_agent, snapshot
from chromium import IMAGE
from discovery import ADDITIONAL, HOST, OUTPUT, PRIMARY, configured_agent, local_service, primary, worker_connection
from hub import Hub, docker, installation, native_arch, wait_until
from web import Client

STORY = "STORY:FIND-01"

DUAL_STACK_FIXTURE = """
import json
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class DualStackServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

class V6OnlyServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        super().server_bind()

journal = threading.Lock()

def make_handler(model_name):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass
        def do_GET(self):
            dest = self.connection.getsockname()[0]
            if dest.startswith("::ffff:"):
                dest = dest[7:]
            with journal:
                print(json.dumps({"port": self.server.server_port, "dest": dest,
                                  "path": self.path, "model": model_name}), flush=True)
            if self.path == "/metrics":
                body = (
                    "process_start_time_seconds 1.8e+09\\n"
                    f'vllm:generation_tokens_total{{model_name="{model_name}",engine="0"}} 42\\n'
                    'vllm:num_requests_waiting{engine="0"} 0\\n'
                    'vllm:num_requests_running{engine="0"} 0\\n'
                )
            else:
                body = json.dumps({"data": [{"id": model_name, "owned_by": "vllm"}]})
            payload = body.encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    return Handler

eth0_ip = sys.argv[1]
servers = [
    DualStackServer(("::", 8100), make_handler("DualStackV4")),
    DualStackServer(("::", 8114), make_handler("DualStackV6")),
    V6OnlyServer(("::", 8101), make_handler("IPv6Only")),
    ThreadingHTTPServer(("0.0.0.0", 8101), make_handler("IPv4Wildcard")),
]
for server in servers:
    threading.Thread(target=server.serve_forever, daemon=True).start()
print("ready", flush=True)
threading.Event().wait()
"""


IPV6_LISTENER_OVERFLOW = """
import socket
import threading

listeners = []
for _ in range(8193):
    sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    sock.bind(("::1", 8000))
    sock.listen(1)
    listeners.append(sock)
print("ready", flush=True)
threading.Event().wait()
"""


def details(admin: Client, name: str) -> str:
    row = next(row for row in snapshot(admin)["agents"] if row["name"] == name)
    return admin.request("/sparks/" + row["id"]).expect(200).text


def verify_dual_stack_dedup(hub: Hub, admin: Client) -> None:
    eth0_ip = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                     hub.network).strip()
    fixture = docker("run", "-d", "--network", "container:" + hub.network, "--entrypoint", "python3",
                     IMAGE, "-u", "-c", DUAL_STACK_FIXTURE, eth0_ip)
    try:
        wait_until(lambda: "ready" in docker("logs", fixture), "Waiting for dual-stack fixture")
        config = {
            "coordination_port": 8102,
            "bindings": [
                {"ip": "127.0.0.1", "port": 8100},
                {"ip": eth0_ip, "port": 8100},
                {"ip": "::1", "port": 8114},
                {"ip": "127.0.0.1", "port": 8114},
                {"ip": "::1", "port": 8101},
                {"ip": "127.0.0.1", "port": 8101},
                {"ip": eth0_ip, "port": 8101},
            ],
        }
        OUTPUT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=OUTPUT) as directory, native_agent(hub.network) as agent:
            path = Path(directory).resolve() / "agent.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            agent.options.extend(["-v", f"{path}:/etc/cendele/agent.json:ro"])
            agent.pair(issue_code(admin, "Dual stack host"), hub.issuer_digest())
            agent.start()

            expected = [
                ("127.0.0.1:8100", ["DualStackV4"]),
                ("[::1]:8114", ["DualStackV6"]),
                ("[::1]:8101", ["IPv6Only"]),
                ("127.0.0.1:8101", ["IPv4Wildcard"]),
            ]

            def observed(peers: list[dict], after: int) -> bool:
                row = next(r for r in snapshot(admin)["agents"] if r["name"] == "Dual stack host")
                latest = row["latest"]
                if not latest or latest["tick"] <= after or latest["peers"] != peers:
                    return False
                services = [(s["endpoint"], s["names"]) for s in latest["services"]]
                if services != expected or not all(s["available"] for s in latest["services"]):
                    raise AssertionError(f"Unexpected dual-stack deduplication: got {services}, expected {expected}")
                return True

            with worker_connection(hub, agent) as connection:
                wait_until(lambda: observed([connection.peer], 1), "Warming listener cache with a live peer")
                overflow = docker("run", "-d", "--ulimit", "nofile=16384:16384", "--network",
                                  "container:" + hub.network, "--entrypoint", "python3",
                                  IMAGE, "-u", "-c", IPV6_LISTENER_OVERFLOW)
                try:
                    wait_until(lambda: docker("logs", overflow).strip() == "ready", "Opening 8193 matching IPv6 listeners")
                    row = next(r for r in snapshot(admin)["agents"] if r["name"] == "Dual stack host")
                    start = row["latest"]["tick"]
                    wait_until(lambda: observed([], start + 1), "Withdrawing peers during a failed listener scan")
                finally:
                    docker("rm", "-fv", overflow)
                wait_until(lambda: observed([connection.peer], start + 2), "Restoring the same peer after overflow")

            requests = [json.loads(line) for line in docker("logs", fixture).splitlines() if line != "ready"]
            for req in requests:
                if req["port"] == 8100 and req["dest"] == eth0_ip:
                    raise AssertionError(f"Duplicate scrape reached dual-stack IPv4 binding: {req}")
                if req["port"] == 8114 and req["dest"] == "127.0.0.1":
                    raise AssertionError(f"Duplicate scrape reached dual-stack IPv4 binding behind IPv6: {req}")
                if req["port"] == 8101 and req["dest"] == eth0_ip:
                    raise AssertionError(f"Duplicate scrape reached IPv4 wildcard behind IPv6-only listener: {req}")
    finally:
        docker("rm", "-fv", fixture)


REUSEPORT_AND_SWITCH_FIXTURE = """
import json
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class DualStackReuseServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

class SpecificReuseServer(ThreadingHTTPServer):
    address_family = socket.AF_INET
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        super().server_bind()

class DualStackServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

journal = threading.Lock()
fault_switch = {"fail": False}

def make_handler(model_name, check_fault=False):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass
        def do_GET(self):
            dest = self.connection.getsockname()[0]
            if dest.startswith("::ffff:"):
                dest = dest[7:]
            with journal:
                print(json.dumps({"port": self.server.server_port, "dest": dest,
                                  "path": self.path, "model": model_name}), flush=True)
            if check_fault and self.path == "/toggle-fault":
                fault_switch["fail"] = True
                self.send_response(204)
                self.end_headers()
                return
            if check_fault and fault_switch["fail"]:
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path == "/metrics":
                body = (
                    "process_start_time_seconds 1.8e+09\\n"
                    f'vllm:generation_tokens_total{{model_name="{model_name}",engine="0"}} 42\\n'
                    'vllm:num_requests_waiting{engine="0"} 0\\n'
                    'vllm:num_requests_running{engine="0"} 0\\n'
                )
            else:
                body = json.dumps({"data": [{"id": model_name, "owned_by": "vllm"}]})
            payload = body.encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    return Handler

eth0_ip = sys.argv[1]
servers = [
    DualStackReuseServer(("::", 8103), make_handler("DualStackShared")),
    SpecificReuseServer((eth0_ip, 8103), make_handler("SpecificIPv4")),
    DualStackServer(("::", 8104), make_handler("SwitchModel", check_fault=True)),
    DualStackReuseServer(("::", 8106), make_handler("DualStackCoexist")),
    SpecificReuseServer(("0.0.0.0", 8106), make_handler("IPv4WildcardCoexist")),
]
for server in servers:
    threading.Thread(target=server.serve_forever, daemon=True).start()
print("ready", flush=True)
threading.Event().wait()
"""


def create_internal_subnet_network(prefix: str) -> tuple[str, str]:
    last_error: RuntimeError | None = None
    for _ in range(16):
        third = secrets.randbelow(200) + 20
        subnet = f"10.244.{third}.0/24"
        name = f"{prefix}-{secrets.token_hex(6)}"
        try:
            network = docker("network", "create", "--internal", "--subnet", subnet, name)
            return network, subnet
        except RuntimeError as err:
            last_error = err
    raise AssertionError(f"Unable to allocate internal Docker subnet network: {last_error}")


def verify_reuseport_and_interface_switch(hub: Hub, admin: Client) -> None:
    eth0_ip = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                     hub.network).strip()
    network, subnet = create_internal_subnet_network("cendele-dedup")
    connected = False
    fixture = ""
    try:
        extra_ip = str(ipaddress.ip_network(subnet)[50])
        fixture = docker("run", "-d", "--network", "container:" + hub.network, "--entrypoint", "python3",
                         IMAGE, "-u", "-c", REUSEPORT_AND_SWITCH_FIXTURE, eth0_ip)
        wait_until(lambda: "ready" in docker("logs", fixture), "Waiting for reuseport and switch fixture")
        config = {
            "bindings": [
                {"ip": "127.0.0.1", "port": 8103},
                {"ip": "::1", "port": 8103},
                {"ip": eth0_ip, "port": 8103},
                {"ip": extra_ip, "port": 8104},
                {"ip": "127.0.0.1", "port": 8104},
                {"ip": "::1", "port": 8106},
                {"ip": "127.0.0.1", "port": 8106},
            ],
        }
        OUTPUT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=OUTPUT) as directory, native_agent(hub.network) as agent:
            path = Path(directory).resolve() / "agent.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            agent.options.extend(["-v", f"{path}:/etc/cendele/agent.json:ro"])
            agent.pair(issue_code(admin, "Switch host"), hub.issuer_digest())
            agent.start()

            def agent_row() -> dict | None:
                return next((r for r in snapshot(admin)["agents"] if r["name"] == "Switch host"), None)

            def latest_for() -> dict | None:
                row = agent_row()
                return row["latest"] if row else None

            def assert_uninterrupted_switch(row: dict, start_tick: int, end_tick: int) -> None:
                seen_ticks = set()
                for point in row["points"]:
                    obs = point.get("observation")
                    if not obs or obs["tick"] < start_tick or obs["tick"] > end_tick:
                        continue
                    seen_ticks.add(obs["tick"])
                    switch_rows = [s for s in obs["services"] if s["endpoint"] in ("127.0.0.1:8104", f"{extra_ip}:8104")]
                    if len(switch_rows) != 1 or not switch_rows[0]["available"] or switch_rows[0]["names"] != ["SwitchModel"]:
                        raise AssertionError(f"Interface failover left a service gap or duplicate at tick {obs['tick']}: {switch_rows}")
                expected_ticks = set(range(start_tick, end_tick + 1))
                if seen_ticks != expected_ticks:
                    raise AssertionError(f"Missing ticks during failover: missing={sorted(expected_ticks - seen_ticks)}")

            wait_until(lambda: bool((row := latest_for()) and row["tick"] >= 4 and row["services"]),
                       "Observing SO_REUSEPORT specific listener and initial loopback binding", timeout=22)
            before = latest_for()
            assert before is not None
            initial = [(s["endpoint"], s["names"], s["available"]) for s in before["services"]]
            expected_initial = [
                ("127.0.0.1:8103", ["DualStackShared"], True),
                (f"{eth0_ip}:8103", ["SpecificIPv4"], True),
                ("127.0.0.1:8104", ["SwitchModel"], True),
                ("[::1]:8106", ["DualStackCoexist"], True),
                ("127.0.0.1:8106", ["IPv4WildcardCoexist"], True),
            ]
            if initial != expected_initial:
                raise AssertionError(f"Unexpected SO_REUSEPORT discovery: got {initial}, expected {expected_initial}")
            requests = [json.loads(line) for line in docker("logs", fixture).splitlines() if line != "ready"]
            for req in requests:
                if req["port"] == 8103 and req["dest"] == "::1":
                    raise AssertionError(f"Duplicate scrape reached IPv6 wildcard alias: {req}")

            docker("network", "connect", "--ip", extra_ip, network, hub.network)
            connected = True
            switch_tick = before["tick"]

            def switched() -> bool:
                row = latest_for()
                return bool(row and row["tick"] >= switch_tick + 5 and
                            any(s["endpoint"] == f"{extra_ip}:8104" and s["available"] for s in row["services"]))

            wait_until(switched, "Switching preferred local binding without restarting the server", timeout=22)
            row = agent_row()
            assert row is not None
            after = row["latest"]
            assert after is not None
            final = [(s["endpoint"], s["names"], s["available"]) for s in after["services"]]
            expected_final = [
                ("127.0.0.1:8103", ["DualStackShared"], True),
                (f"{eth0_ip}:8103", ["SpecificIPv4"], True),
                (f"{extra_ip}:8104", ["SwitchModel"], True),
                ("[::1]:8106", ["DualStackCoexist"], True),
                ("127.0.0.1:8106", ["IPv4WildcardCoexist"], True),
            ]
            if final != expected_final:
                raise AssertionError(f"Deduplicated binding left stale evidence: got {final}, expected {expected_final}")
            assert_uninterrupted_switch(row, switch_tick, after["tick"])
            if "Service unavailable" in details(admin, "Switch host"):
                raise AssertionError("Deduplicated binding produced a Service unavailable warning")

            docker("network", "disconnect", network, hub.network)
            connected = False
            revert_tick = after["tick"]

            def reverted() -> bool:
                cur = latest_for()
                return bool(cur and cur["tick"] >= revert_tick + 5 and
                            any(s["endpoint"] == "127.0.0.1:8104" and s["available"] for s in cur["services"]))

            wait_until(reverted, "Reverting to fallback binding after preferred interface removal", timeout=22)
            reverted_row = agent_row()
            assert reverted_row is not None
            reverted_latest = reverted_row["latest"]
            assert reverted_latest is not None
            reverted_services = [(s["endpoint"], s["names"], s["available"]) for s in reverted_latest["services"]]
            if reverted_services != expected_initial:
                raise AssertionError(f"Removed preferred interface left stale evidence: got {reverted_services}, expected {expected_initial}")
            assert_uninterrupted_switch(reverted_row, revert_tick, reverted_latest["tick"])
            if "Service unavailable" in details(admin, "Switch host"):
                raise AssertionError("Removed preferred interface produced a stale Service unavailable warning")

            docker("exec", fixture, "python3", "-c",
                   "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8104/toggle-fault').read()")
            docker("network", "connect", "--ip", extra_ip, network, hub.network)
            connected = True
            outage_tick = reverted_latest["tick"]

            def outage_preserved() -> bool:
                cur = latest_for()
                if not cur or cur["tick"] < outage_tick + 4:
                    return False
                rows = [s for s in cur["services"] if s["endpoint"] == f"{extra_ip}:8104"]
                return bool(rows and rows[0]["available"] is False and (rows[0].get("missing_seconds") or 0) >= 3)

            wait_until(outage_preserved, "Preserving real service outage across representative failover", timeout=22)
            if "Service unavailable" not in details(admin, "Switch host"):
                raise AssertionError("Real outage during failover disappeared from the dashboard")
    finally:
        if fixture:
            docker("rm", "-fv", fixture)
        if connected:
            docker("network", "disconnect", network, hub.network)
        docker("network", "rm", network)


UNRELATED_LISTENERS_FIXTURE = """
import json
import resource
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
if soft < 16384:
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(16384, hard), hard))

filler = []
for _ in range(8200):
    sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    sock.bind(("::1", 0))
    sock.listen(1)
    filler.append(sock)

journal = threading.Lock()

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass
    def do_GET(self):
        dest = self.connection.getsockname()[0]
        with journal:
            print(json.dumps({"port": self.server.server_port, "dest": dest, "path": self.path}), flush=True)
        if self.path == "/metrics":
            body = (
                "process_start_time_seconds 1.8e+09\\n"
                'vllm:generation_tokens_total{model_name="IPv4Wildcard",engine="0"} 42\\n'
                'vllm:num_requests_waiting{engine="0"} 0\\n'
                'vllm:num_requests_running{engine="0"} 0\\n'
            )
        else:
            body = json.dumps({"data": [{"id": "IPv4Wildcard", "owned_by": "vllm"}]})
        payload = body.encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

server = ThreadingHTTPServer(("0.0.0.0", 8105), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
print("ready", flush=True)
threading.Event().wait()
"""


def verify_ipv4_dedup_with_unrelated_ipv6_listeners(hub: Hub, admin: Client) -> None:
    eth0_ip = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                     hub.network).strip()
    fixture = docker("run", "-d", "--network", "container:" + hub.network, "--entrypoint", "python3",
                     IMAGE, "-u", "-c", UNRELATED_LISTENERS_FIXTURE)
    try:
        wait_until(lambda: "ready" in docker("logs", fixture), "Waiting for unrelated IPv6 listeners")
        config = {
            "bindings": [
                {"ip": "127.0.0.1", "port": 8105},
                {"ip": eth0_ip, "port": 8105},
            ],
        }
        OUTPUT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=OUTPUT) as directory, native_agent(hub.network) as agent:
            path = Path(directory).resolve() / "agent.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            agent.options.extend(["-v", f"{path}:/etc/cendele/agent.json:ro"])
            agent.pair(issue_code(admin, "Listener load host"), hub.issuer_digest())
            agent.start()

            def ready() -> bool:
                agent_row = next((row for row in snapshot(admin)["agents"] if row["name"] == "Listener load host"), None)
                latest = agent_row["latest"] if agent_row else None
                return bool(latest and latest["tick"] >= 2 and latest["services"])

            wait_until(ready, "Observing IPv4 wildcard with unrelated IPv6 listeners", timeout=22)
            agent_row = next(row for row in snapshot(admin)["agents"] if row["name"] == "Listener load host")
            services = [(s["endpoint"], s["names"]) for s in agent_row["latest"]["services"]]
            expected = [("127.0.0.1:8105", ["IPv4Wildcard"])]
            if services != expected:
                raise AssertionError(f"Unrelated IPv6 listeners broke IPv4 wildcard deduplication: got {services}, expected {expected}")
            requests = [json.loads(line) for line in docker("logs", fixture).splitlines() if line != "ready"]
            for req in requests:
                if req["dest"] == eth0_ip:
                    raise AssertionError(f"Duplicate scrape reached IPv4 wildcard alias under IPv6 listener load: {req}")
    finally:
        docker("rm", "-fv", fixture)


FAULT_ISOLATION_FIXTURE = """
import json
import resource
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
if soft < 16384:
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(16384, hard), hard))

class DualStackServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    allow_reuse_address = True
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

class V6OnlyServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    allow_reuse_address = True
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        super().server_bind()

class SpecificV4Server(ThreadingHTTPServer):
    allow_reuse_address = True

eth0_ip = sys.argv[1]
state = {"malformed_8109": False, "fail_8108_wildcard": True}
filler = []
holder = {}

def make_handler(model_name, mode="normal"):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass
        def do_GET(self):
            if mode == "control":
                if self.path == "/load-on":
                    while len(filler) < 8200:
                        sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
                        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                        sock.bind(("::1", 0))
                        sock.listen(1)
                        filler.append(sock)
                elif self.path == "/load-off":
                    while filler:
                        filler.pop().close()
                elif self.path == "/malformed-8109":
                    state["malformed_8109"] = True
                elif self.path == "/replace-8108":
                    holder["spec_8108"].shutdown()
                    holder["spec_8108"].server_close()
                    srv = DualStackServer(("::", 8108), make_handler("WildcardNew", mode="wild8108"))
                    holder["wild_8108"] = srv
                    threading.Thread(target=srv.serve_forever, daemon=True).start()
                elif self.path == "/heal-8108":
                    state["fail_8108_wildcard"] = False
                self.send_response(204)
                self.end_headers()
                return
            if mode == "wild8108" and state["fail_8108_wildcard"]:
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if mode == "mal8109" and state["malformed_8109"]:
                payload = b"not valid metrics\\n"
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            if self.path == "/metrics":
                start_time = "1.9e+09" if mode == "wild8108" else "1.8e+09"
                body = (
                    f"process_start_time_seconds {start_time}\\n"
                    f'vllm:generation_tokens_total{{model_name="{model_name}",engine="0"}} 42\\n'
                    'vllm:num_requests_waiting{engine="0"} 0\\n'
                    'vllm:num_requests_running{engine="0"} 0\\n'
                )
            else:
                body = json.dumps({"data": [{"id": model_name, "owned_by": "vllm"}]})
            payload = body.encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    return Handler

spec_8108 = SpecificV4Server((eth0_ip, 8108), make_handler("SpecificOld"))
holder["spec_8108"] = spec_8108
servers = [
    SpecificV4Server(("127.0.0.1", 8199), make_handler("Control", mode="control")),
    V6OnlyServer(("::", 8000), make_handler("V6OnlyAlone")),
    spec_8108,
    DualStackServer(("::", 8109), make_handler("MalModel", mode="mal8109")),
    DualStackServer(("::", 8110), make_handler("DumpWildcard")),
]
for server in servers:
    threading.Thread(target=server.serve_forever, daemon=True).start()
print("ready", flush=True)
threading.Event().wait()
"""


def verify_failover_fault_isolation(hub: Hub, admin: Client) -> None:
    eth0_ip = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                     hub.network).strip()
    network, subnet = create_internal_subnet_network("cendele-fault")
    connected = False
    fixture = ""
    try:
        extra_ip = str(ipaddress.ip_network(subnet)[51])
        fixture = docker("run", "-d", "--network", "container:" + hub.network, "--entrypoint", "python3",
                         IMAGE, "-u", "-c", FAULT_ISOLATION_FIXTURE, eth0_ip)
        wait_until(lambda: "ready" in docker("logs", fixture), "Waiting for fault isolation fixture")

        def control(path: str) -> None:
            docker("exec", fixture, "python3", "-c",
                   f"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8199{path}').read()")

        config = {
            "bindings": [
                {"ip": "::1", "port": 8000},
                {"ip": "127.0.0.1", "port": 8108},
                {"ip": eth0_ip, "port": 8108},
                {"ip": extra_ip, "port": 8109},
                {"ip": "127.0.0.1", "port": 8109},
                {"ip": extra_ip, "port": 8110},
                {"ip": "127.0.0.1", "port": 8110},
            ],
        }
        OUTPUT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=OUTPUT) as directory, native_agent(hub.network) as agent:
            path = Path(directory).resolve() / "agent.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            agent.options.extend(["-v", f"{path}:/etc/cendele/agent.json:ro"])
            agent.pair(issue_code(admin, "Fault isolation host"), hub.issuer_digest())
            agent.start()

            def latest_for() -> dict | None:
                row = next((r for r in snapshot(admin)["agents"] if r["name"] == "Fault isolation host"), None)
                return row["latest"] if row else None

            wait_until(lambda: bool((row := latest_for()) and row["tick"] >= 3 and
                                    len(row["services"]) == 4),
                       "Observing initial V6-only, specific, and dual-stack services", timeout=22)
            initial = latest_for()
            assert initial is not None
            initial_map = {s["endpoint"]: (s["names"], s["available"], s["generation"]) for s in initial["services"]}
            if initial_map.get("[::1]:8000", (None, None, None))[:2] != (["V6OnlyAlone"], True):
                raise AssertionError(f"IPv6-only listener behind IPv4 binding failed: {initial_map}")
            if initial_map.get(f"{eth0_ip}:8108", (None, None, None))[:2] != (["SpecificOld"], True):
                raise AssertionError(f"Specific IPv4 listener missing: {initial_map}")
            old_gen_8108 = initial_map[f"{eth0_ip}:8108"][2]

            control("/replace-8108")
            replace_tick = initial["tick"]
            wait_until(lambda: bool((row := latest_for()) and row["tick"] >= replace_tick + 3),
                       "Observing local specific-to-wildcard replacement", timeout=22)
            replaced = latest_for()
            assert replaced is not None
            for svc in replaced["services"]:
                if svc["endpoint"] in ("127.0.0.1:8108", f"{eth0_ip}:8108"):
                    raise AssertionError(f"Specific listener cache transferred or stuck on wildcard replacement: {svc}")
            control("/heal-8108")
            wait_until(lambda: bool((row := latest_for()) and
                                    any(s["endpoint"] == "127.0.0.1:8108" and s["names"] == ["WildcardNew"]
                                        and s["generation"] != old_gen_8108 for s in row["services"])),
                       "Observing healthy replacement wildcard on port 8108", timeout=22)

            docker("network", "connect", "--ip", extra_ip, network, hub.network)
            connected = True
            wait_until(lambda: bool((row := latest_for()) and
                                    any(s["endpoint"] == f"{extra_ip}:8110" and s["available"] for s in row["services"]) and
                                    any(s["endpoint"] == f"{extra_ip}:8109" and s["available"] for s in row["services"])),
                       "Observing dual-stack services on extra_ip", timeout=22)

            docker("network", "disconnect", network, hub.network)
            connected = False
            wait_until(lambda: bool((row := latest_for()) and
                                    any(s["endpoint"] == "127.0.0.1:8109" and s["available"] for s in row["services"]) and
                                    not any(s["endpoint"] == f"{extra_ip}:8109" for s in row["services"])),
                       "Returning port 8109 to loopback before malformed response failover", timeout=22)

            control("/load-on")
            control("/malformed-8109")
            docker("network", "connect", "--ip", extra_ip, network, hub.network)
            connected = True
            load_tick = (latest_for() or {})["tick"]
            wait_until(lambda: bool((row := latest_for()) and row["tick"] >= load_tick + 3),
                       "Scraping healthy 8110 and malformed 8109 under IPv6 listener load", timeout=22)

            control("/load-off")
            recover_tick = (latest_for() or {})["tick"]
            wait_until(lambda: bool((row := latest_for()) and row["tick"] >= recover_tick + 3 and
                                    any(s["endpoint"] == f"{extra_ip}:8109" and not s["available"]
                                        and (s.get("missing_seconds") or 0) >= 3 for s in row["services"])),
                       "Handing off 8109 outage after malformed HTTP 200 under IPv6 listener load", timeout=22)

            control("/load-on")
            pre_remove_tick = (latest_for() or {})["tick"]
            wait_until(lambda: bool((row := latest_for()) and row["tick"] >= pre_remove_tick + 3 and
                                    any(s["endpoint"] == f"{extra_ip}:8110" and s["available"] for s in row["services"])),
                       "Keeping 8110 healthy under IPv6 listener load", timeout=22)
            control("/load-off")
            docker("network", "disconnect", network, hub.network)
            connected = False
            remove_tick = (latest_for() or {})["tick"]
            wait_until(lambda: bool((row := latest_for()) and row["tick"] >= remove_tick + 4 and
                                    any(s["endpoint"] == "127.0.0.1:8110" and s["available"] for s in row["services"])),
                       "Failing over 8110 cleanly after IPv6 listener load and interface removal", timeout=22)
            final = latest_for()
            assert final is not None
            if any(s["endpoint"] == f"{extra_ip}:8110" for s in final["services"]):
                raise AssertionError(f"Removed 8110 interface left stale warning after IPv6 listener load: {final['services']}")
    finally:
        if fixture:
            docker("rm", "-fv", fixture)
        if connected:
            docker("network", "disconnect", network, hub.network)
        docker("network", "rm", network)


TRANSITIONS_AND_BACKOFF_FIXTURE = """
import json
import resource
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
if soft < 16384:
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(16384, hard), hard))

filler = []
for _ in range(8200):
    sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    sock.bind(("::1", 0))
    sock.listen(1)
    filler.append(sock)

class DualStackReuseServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    allow_reuse_address = True
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

class SpecificReuseServer(ThreadingHTTPServer):
    allow_reuse_address = True
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        super().server_bind()

eth0_ip = sys.argv[1]
journal = threading.Lock()
state = {"t8111": 100, "t8112_wild": 1000, "wild_8112_step": False, "fail_8113": False}
holder = {}

def make_handler(kind):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass
        def do_GET(self):
            dest = self.connection.getsockname()[0]
            if dest.startswith("::ffff:"):
                dest = dest[7:]
            with journal:
                if kind in ("f8000", "d8111"):
                    print(json.dumps({"kind": kind, "port": self.server.server_port,
                                      "dest": dest, "path": self.path}), flush=True)
            if kind == "control":
                if self.path == "/drop-spec-8112":
                    holder["spec_8112"].shutdown()
                    holder["spec_8112"].server_close()
                    state["wild_8112_step"] = True
                elif self.path == "/fail-8113":
                    state["fail_8113"] = True
                elif self.path == "/move-spec-8113":
                    holder["spec_8113"].shutdown()
                    holder["spec_8113"].server_close()
                    srv = SpecificReuseServer((eth0_ip, 8113), make_handler("spec8113"))
                    holder["spec_8113"] = srv
                    threading.Thread(target=srv.serve_forever, daemon=True).start()
                self.send_response(204)
                self.end_headers()
                return
            if kind == "f8000" or (kind == "wild8113" and state["fail_8113"]):
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if kind == "d8111":
                if self.path == "/metrics":
                    with journal:
                        state["t8111"] += 42
                        val = state["t8111"]
                    body = (
                        "process_start_time_seconds 1.8e+09\\n"
                        f'vllm:generation_tokens_total{{model_name="RateDual",engine="0"}} {val}\\n'
                        'vllm:num_requests_waiting{engine="0"} 0\\n'
                        'vllm:num_requests_running{engine="0"} 0\\n'
                    )
                else:
                    body = json.dumps({"data": [{"id": "RateDual", "owned_by": "vllm"}]})
            elif kind == "spec8112":
                if self.path == "/metrics":
                    body = (
                        "process_start_time_seconds 1.8e+09\\n"
                        'vllm:generation_tokens_total{model_name="SpecificOld",engine="0"} 100\\n'
                        'vllm:num_requests_waiting{engine="0"} 0\\n'
                        'vllm:num_requests_running{engine="0"} 0\\n'
                    )
                else:
                    body = json.dumps({"data": [{"id": "SpecificOld", "owned_by": "vllm"}]})
            elif kind == "wild8112":
                if self.path == "/metrics":
                    with journal:
                        if state["wild_8112_step"]:
                            state["t8112_wild"] += 42
                        val = state["t8112_wild"]
                    body = (
                        "process_start_time_seconds 1.8e+09\\n"
                        f'vllm:generation_tokens_total{{model_name="WildcardNew",engine="0"}} {val}\\n'
                        'vllm:num_requests_waiting{engine="0"} 0\\n'
                        'vllm:num_requests_running{engine="0"} 0\\n'
                    )
                else:
                    body = json.dumps({"data": [{"id": "WildcardNew", "owned_by": "vllm"}]})
            elif kind == "wild8113":
                model = "OutageWild"
                if self.path == "/metrics":
                    body = (
                        "process_start_time_seconds 1.8e+09\\n"
                        f'vllm:generation_tokens_total{{model_name="{model}",engine="0"}} 42\\n'
                        'vllm:num_requests_waiting{engine="0"} 0\\n'
                        'vllm:num_requests_running{engine="0"} 0\\n'
                    )
                else:
                    body = json.dumps({"data": [{"id": model, "owned_by": "vllm"}]})
            else:
                model = "SpecificAdded"
                if self.path == "/metrics":
                    body = (
                        "process_start_time_seconds 1.9e+09\\n"
                        f'vllm:generation_tokens_total{{model_name="{model}",engine="0"}} 42\\n'
                        'vllm:num_requests_waiting{engine="0"} 0\\n'
                        'vllm:num_requests_running{engine="0"} 0\\n'
                    )
                else:
                    body = json.dumps({"data": [{"id": model, "owned_by": "vllm"}]})
            payload = body.encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    return Handler

spec_8112 = SpecificReuseServer((eth0_ip, 8112), make_handler("spec8112"))
holder["spec_8112"] = spec_8112
spec_8113 = SpecificReuseServer(("127.0.0.1", 8113), make_handler("spec8113"))
holder["spec_8113"] = spec_8113
servers = [
    SpecificReuseServer(("127.0.0.1", 8198), make_handler("control")),
    SpecificReuseServer(("0.0.0.0", 8000), make_handler("f8000")),
    DualStackReuseServer(("::", 8111), make_handler("d8111")),
    spec_8112,
    DualStackReuseServer(("::", 8112), make_handler("wild8112")),
    DualStackReuseServer(("::", 8113), make_handler("wild8113")),
    spec_8113,
]
for server in servers:
    threading.Thread(target=server.serve_forever, daemon=True).start()
print("ready", flush=True)
threading.Event().wait()
"""


def fresh_transition(view: dict) -> dict | None:
    agent = next((row for row in view["agents"] if row["name"] == "Transition host"), None)
    if not agent or agent["age_ms"] is None or agent["age_ms"] >= 1000:
        return None
    return agent["latest"]


def verify_listener_transitions_and_backoff(hub: Hub, admin: Client) -> None:
    eth0_ip = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                     hub.network).strip()
    fixture = docker("run", "-d", "--network", "container:" + hub.network, "--entrypoint", "python3",
                     IMAGE, "-u", "-c", TRANSITIONS_AND_BACKOFF_FIXTURE, eth0_ip)
    try:
        wait_until(lambda: "ready" in docker("logs", fixture), "Waiting for transitions and backoff fixture")

        def control(path: str) -> None:
            docker("exec", fixture, "python3", "-c",
                   f"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8198{path}').read()")

        config = {
            "bindings": [
                {"ip": eth0_ip, "port": 8000},
                {"ip": "127.0.0.1", "port": 8111},
                {"ip": eth0_ip, "port": 8111},
                {"ip": eth0_ip, "port": 8112},
                {"ip": "127.0.0.1", "port": 8112},
                {"ip": eth0_ip, "port": 8113},
                {"ip": "127.0.0.1", "port": 8113},
            ],
        }
        OUTPUT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=OUTPUT) as directory, native_agent(hub.network) as agent:
            path = Path(directory).resolve() / "agent.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            agent.options.extend(["-v", f"{path}:/etc/cendele/agent.json:ro"])
            agent.pair(issue_code(admin, "Transition host"), hub.issuer_digest())
            agent.start()

            def transition(check: Callable[[dict], bool], description: str) -> tuple[dict, dict]:
                result: tuple[dict, dict] | None = None

                def ready() -> bool:
                    nonlocal result
                    view = snapshot(admin)
                    row = fresh_transition(view)
                    if row is None or not check(row):
                        return False
                    result = view, row
                    return True

                wait_until(ready, description, timeout=22)
                assert result is not None
                return result

            view, before = transition(lambda row: row["tick"] >= 4 and len(row["services"]) == 5,
                                      "Observing dual-stack rate under 8200 IPv6 sockets and specific listeners")
            by_ep = {s["endpoint"]: s for s in before["services"]}
            if set(by_ep) != {
                "127.0.0.1:8111", f"{eth0_ip}:8112", "127.0.0.1:8112",
                f"{eth0_ip}:8113", "127.0.0.1:8113",
            }:
                raise AssertionError(f"Unexpected endpoints under 8200 IPv6 sockets: {sorted(by_ep)}")
            rate_8111 = view["inference"]["totals"]["tokens_per_second"]
            if rate_8111 != 42:
                raise AssertionError(f"Expected 42 tok/s for deduplicated dual-stack service, got {rate_8111}")
            old_spec_gen = by_ep[f"{eth0_ip}:8112"]["generation"]
            old_wild_gen = by_ep["127.0.0.1:8112"]["generation"]
            if old_spec_gen != old_wild_gen:
                raise AssertionError(f"Expected matching start generations before drop: {old_spec_gen} vs {old_wild_gen}")

            control("/drop-spec-8112")
            drop_tick = before["tick"]
            view_after_drop, after_drop = transition(
                lambda row: row["tick"] >= drop_tick + 3 and
                "127.0.0.1:8112" not in {s["endpoint"] for s in row["services"]},
                "Replacing specific binding with wildcard sharing identical start timestamp")
            ep_after = {s["endpoint"]: s for s in after_drop["services"]}
            if ep_after[f"{eth0_ip}:8112"]["generation"] == old_spec_gen:
                raise AssertionError(
                    f"Specific-to-wildcard takeover reused previous specific generation {old_spec_gen}"
                )
            host_agent = next(r for r in view_after_drop["agents"] if r["name"] == "Transition host")
            for point in host_agent["points"]:
                obs = point.get("observation") or {}
                if obs.get("tick", 0) < drop_tick:
                    continue
                for svc in point.get("inference") or []:
                    tps = svc.get("tokens_per_second")
                    if tps is not None and tps > 120:
                        raise AssertionError(
                            f"False throughput spike on transition tick {obs.get('tick')}: {svc}"
                        )
            total_rate = view_after_drop["inference"]["totals"]["tokens_per_second"]
            if total_rate is None or total_rate > 120:
                raise AssertionError(f"False throughput spike on specific-to-wildcard replacement: {total_rate}")

            control("/fail-8113")
            transition(lambda row: any(s["endpoint"] == f"{eth0_ip}:8113" and not s["available"]
                                       and (s.get("missing_seconds") or 0) >= 3 for s in row["services"]) and
                       any(s["endpoint"] == "127.0.0.1:8113" and s["available"]
                           and s["names"] == ["SpecificAdded"] for s in row["services"]),
                       "Observing wildcard outage alongside specific listener on port 8113")
            control("/move-spec-8113")
            _, final_latest = transition(
                lambda row: any(s["endpoint"] == f"{eth0_ip}:8113" and s["available"]
                                and s["names"] == ["SpecificAdded"] for s in row["services"]) and
                any(s["endpoint"] == "127.0.0.1:8113" and not s["available"]
                    and (s.get("missing_seconds") or 0) >= 3 for s in row["services"]),
                "Preserving wildcard outage on fallback when specific listener moves from B to A on port 8113")
            logs = [json.loads(line) for line in docker("logs", fixture).splitlines() if line != "ready"]
            f8000_v4 = [r for r in logs if r["kind"] == "f8000" and r["dest"] == "127.0.0.1"]
            f8000_dup = [r for r in logs if r["kind"] == "f8000" and r["dest"] == eth0_ip]
            d8111_dup = [r for r in logs if r["kind"] == "d8111" and r["dest"] == eth0_ip]
            if f8000_dup:
                raise AssertionError(f"Duplicate scrape reached eth0:8000: {f8000_dup}")
            if d8111_dup:
                raise AssertionError(f"Duplicate scrape reached eth0:8111 under 8200 IPv6 sockets: {d8111_dup}")
            if len(f8000_v4) > (final_latest["tick"] // 4) + 3:
                raise AssertionError(
                    f"Stable duplicate alias broke unseen-service backoff: {len(f8000_v4)} scrapes in {final_latest['tick']} ticks"
                )
    finally:
        docker("rm", "-fv", fixture)


def reading(admin: Client, check: Callable[[dict], bool], description: str, after: int = 0) -> dict:
    result = {}

    def ready() -> bool:
        row = snapshot(admin)["agents"][0]["latest"]
        if not row or row["tick"] <= after:
            return False
        if row["measurements"].get("memory_available") is None:
            raise AssertionError("A local service failure suppressed hardware readings")
        if "private" in str(row["services"]):
            raise AssertionError("Unexpected disclosure from model inventory or labels")
        if not check(primary(row)):
            return False
        result.update(row)
        return True

    wait_until(ready, description, timeout=22)
    return result


def verify_inventory(points: list[dict], requests: list[dict], generation: str) -> None:
    reports = [point["observation"] for point in points if point.get("observation")]
    first = next((i for i, row in enumerate(reports) if primary(row)), len(reports))
    reports = reports[first:]
    for offset, row in enumerate(reports):
        service = primary(row)
        if row["tick"] != reports[0]["tick"] + offset or not service.get("available"):
            raise AssertionError(f"Interrupted model history at tick {row['tick']}")
        if service["names"] == ["Replacement", "Replica"]:
            if not 15 < offset < 30 or service["generation"] == generation:
                raise AssertionError(f"Model replacement did not start a new run before the next refresh: {row['tick']}")
            break
        expected = ["Original"] if offset < 15 else ["Original", "Alias"]
        if service["names"] != expected or service["generation"] != generation:
            raise AssertionError(f"Expected {expected} in the original run at tick {row['tick']}, got {service}")
    else:
        raise AssertionError("Missing replacement in the model history")
    calls = [r["path"] for r in requests if r["port"] == 8000 and r["model"] == "Original"]
    expected_calls = ["/v1/models"] + ["/metrics"] * 16 + ["/v1/models"] + ["/metrics"] * (offset - 16)
    if calls != expected_calls:
        raise AssertionError(f"Expected a single scrape per tick and inventory every 15 ticks, got {calls}")


def verify_observation_controls() -> None:
    check = TestCase()

    def history(refresh: int, replacement: int) -> list[dict]:
        points = []
        for tick in range(1, replacement + 1):
            names = ["Original"] if tick < refresh else ["Original", "Alias"]
            service = {"endpoint": PRIMARY, "available": True, "names": names, "generation": "one"}
            if tick == replacement:
                service.update(names=["Replacement", "Replica"], generation="two")
            points.append({"observation": {"tick": tick, "services": [service]}})
        return points

    inventory = {"port": 8000, "model": "Original", "path": "/v1/models"}
    scrape = {**inventory, "path": "/metrics"}
    calls = [inventory] + [scrape] * 16 + [inventory]
    verify_inventory(history(16, 17), calls, "one")
    delayed = history(16, 18)
    verify_inventory(delayed, calls + [scrape], "one")
    for refresh in (15, 17):
        with check.assertRaises(AssertionError):
            verify_inventory(history(refresh, 18), calls + [scrape], "one")
    for wrong_calls in (calls, calls + [scrape, scrape], calls[:16] + [inventory, scrape, scrape]):
        with check.assertRaises(AssertionError):
            verify_inventory(delayed, wrong_calls, "one")
    with check.assertRaises(AssertionError):
        verify_inventory(delayed[:15] + delayed[16:], calls + [scrape], "one")
    for tick in (16, 18):
        broken = history(16, 18)
        primary(broken[tick - 1]["observation"])["generation"] = "two" if tick == 16 else "one"
        with check.assertRaises(AssertionError):
            verify_inventory(broken, calls + [scrape], "one")
    agent = {"name": "Transition host", "latest": {"tick": 4}, "age_ms": 999}
    check.assertEqual(fresh_transition({"agents": [agent]}), {"tick": 4})
    check.assertIsNone(fresh_transition({"agents": [{**agent, "age_ms": 1000}]}))


def verify_native_decisions() -> None:
    root = Path(__file__).resolve().parents[2]
    compiler = docker("build", "-q", "--target", "toolchain", "-f", "deploy/hub/Dockerfile", ".")
    sources = ("-v", f"{root / 'src/discovery/native'}:/native:ro",
               "-v", f"{root / 'tests/native/discovery'}:/cases:ro")
    build = "clang -Wall -Wextra -Werror -I/native"
    result = docker(
        "run", "--rm", "--network", "none", *sources, compiler, "sh", "-ec",
        f"{build} /native/listeners.c /cases/listeners.c -o /tmp/listeners && /tmp/listeners",
    )
    if "a_known_proxy_alone_does_not_keep_a_service_alive" not in result.splitlines():
        raise AssertionError("The listener transitions did not finish")
    print(result, flush=True)
    compile_candidates = (f"{build} /native/candidates.c /native/processes.c /native/peers.c "
                          "/cases/candidates.c -o /build/candidates")
    result = docker(
        "run", "--rm", "--network", "none", "--user", "10501:10501", "--cap-drop", "ALL",
        "--tmpfs", "/build:exec,mode=1777", *sources, compiler, "sh", "-ec",
        f"{compile_candidates}; ln /build/candidates /build/llama-server; /build/candidates /build/llama-server",
    )
    if "a_real_listener_and_a_closed_port_are_distinct_from_a_skipped_lookup" not in result.splitlines() or \
            "an_expired_deadline_keeps_the_last_candidates" not in result.splitlines():
        raise AssertionError("The engine candidate cases did not finish")
    print(result, flush=True)
    engine = docker(
        "run", "-d", "-v", "/build", *sources, compiler, "sh", "-ec",
        f"{compile_candidates}; for name in llama-server ollama docker-proxy tensorfold; do ln /build/candidates /build/$name; done; "
        "/build/docker-proxy -proto tcp -host-ip 0.0.0.0 -host-port 28000 -container-ip $(hostname -i) "
        "-container-port 19000 & exec /build/ollama serve",
    )
    try:
        wait_until(lambda: docker("logs", engine).split() == ["r", "r"], "Starting an engine with a runner in a container")
        scan = ("--user", "10501:10501")
        shared = docker("exec", *scan, engine, "/build/candidates", "scan").strip()
        separate = docker("run", "--rm", "--network", "none", "--cap-drop", "ALL", *scan, "--pid", "container:" + engine,
                          "--volumes-from", engine, compiler, "/build/candidates", "scan").strip()
        if shared != "llamacpp 127.0.0.1 19001 0 0 0 0 1":
            raise AssertionError(f"Unexpected engines in the shared network namespace: {shared}")
        if separate != "ollama 127.0.0.1 28000 0 0 0 1 0":
            raise AssertionError(f"Unexpected engines from another network namespace: {separate}")
        group = docker("run", "-d", "--volumes-from", engine, compiler, "/build/tensorfold", "serve", "model",
                       "--rank", "1", "--master-port", "19002")
        try:
            wait_until(lambda: docker("logs", group).strip() == "r", "Starting a group on its own coordination port")
            head, remote = (docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name)
                            for name in (group, engine))
            docker("exec", "-d", engine, "python3", "-c",
                   "import socket, threading; peer = socket.create_connection(('" + head + "', 19002)); "
                   "threading.Event().wait()")

            def recognised() -> bool:
                rows = docker("exec", *scan, group, "/build/candidates", "peers").splitlines()
                if len(rows) != 2:
                    return False
                local_ip, local_port, remote_ip, _, worker, kind = rows[1].split()
                return (local_ip, local_port, remote_ip, worker, kind) == (head, "19002", remote, "1", "tensorfold")

            wait_until(recognised, "Recognising a group on the port of its start command")
        finally:
            docker("rm", "-f", group)
    finally:
        docker("rm", "-fv", engine)


def main() -> None:
    verify_observation_controls()
    verify_native_decisions()
    with installation(native_arch()) as hub:
        hub.init()
        hub.start()
        admin = Client(hub)
        admin.sign_in()
        with local_service(hub) as source, configured_agent(hub.network) as agent:
            agent.pair(issue_code(admin, HOST), hub.issuer_digest())
            agent.start()
            original = reading(admin, lambda s: s.get("names") == ["Original"], "Discovering the first model")
            endpoints = [entry["endpoint"] for entry in original["services"]]
            if endpoints != [PRIMARY, ADDITIONAL]:
                raise AssertionError("The configured binding or canonical endpoint identity is incorrect")
            initial = primary(original)
            if initial["engines"] != [{
                "scope": "0", "tokens": 42, "running": 1, "cache": 0.125, "waiting": 0, "first_count": 24,
                "buckets": [{"upper_seconds": 0.5, "count": 21}, {"upper_seconds": None, "count": 24}],
            }]:
                raise AssertionError("Unexpected typed metrics from the shared scrape")
            source.change("Original", "Alias", "Alias")
            alias = reading(admin, lambda s: s.get("names") == ["Original", "Alias"],
                            "Refreshing the unchanged model inventory")
            if primary(alias)["generation"] != initial["generation"]:
                raise AssertionError("An alias addition changed the run identity")

            source.change("Replacement", "Replica")
            replaced = reading(admin, lambda s: s.get("names") == ["Replacement", "Replica"],
                               "Detecting a model change before the scheduled refresh")
            verify_inventory(snapshot(admin)["agents"][0]["points"], source.requests(), initial["generation"])
            if primary(replaced)["generation"] == initial["generation"]:
                raise AssertionError("The model change reused the previous run identity")
            if "Replica" not in details(admin, HOST):
                raise AssertionError("Initial dashboard omitted the replacement inventory")

            for fault in ("deny", "redirect", "broken", "large"):
                label = "Public-" + fault
                source.change(label, "private", inventory=fault)
                reading(admin, lambda s: s.get("names") == [label], "Retaining the metrics label on " + fault)
            source.change("/private/model", inventory="deny")
            reading(admin, lambda s: s.get("available") and not s["names"], "Suppressing an unsafe label")

            for fault in ("deny", "redirect", "broken", "large", "slow"):
                name = "Valid-" + fault
                source.change(name)
                before = reading(admin, lambda s: s.get("names") == [name], "Rediscovering a permitted service")
                source.change(name, metrics=fault)
                missing = reading(admin, lambda s: s.get("available") is False,
                                  "Suppressing a " + fault + " response", before["tick"])
                if primary(missing)["names"] or primary(missing)["engines"]:
                    raise AssertionError("Exposed stale service data while metrics were invalid")
                if not any(s["endpoint"] == ADDITIONAL and s["available"] for s in missing["services"]):
                    raise AssertionError("A failing endpoint suppressed the independent local service")
            for request in source.requests():
                if request["auth"] or request["port"] not in (8000, 8100) or request["path"] not in ("/metrics", "/v1/models"):
                    raise AssertionError("The reader followed a redirect, left the allowlist or sent credentials")
            source.stop()
            stopped = reading(admin, lambda s: s.get("missing_seconds", 0) >= 3, "Flagging a withdrawn service")
            if stopped["tick"] <= missing["tick"] or "Service unavailable" not in details(admin, HOST):
                raise AssertionError("Withdrawal did not leave a warning alongside fresh hardware")
            with worker_connection(hub, agent) as connection:
                def linked(worker: bool = True, after: int = 0) -> bool:
                    row = snapshot(admin)["agents"][0]["latest"]
                    expected = dict(connection.peer, worker=worker)
                    if not worker:
                        del expected["kind"]
                    return (row["tick"] > after and row["peers"] == [expected]
                            and expected["local_ip"] in row["addresses"])

                wait_until(linked, "Observing the worker signal and established coordination socket")
                start = snapshot(admin)["agents"][0]["latest"]["tick"]
                scans = connection.unrelated_reads()
                wait_until(lambda: linked(after=start + 2), "Checking a stable worker on consecutive reports")
                if connection.unrelated_reads() > scans:
                    raise AssertionError("Stable worker detection repeatedly read unrelated process names")
                connection.withdraw_worker()
                wait_until(lambda: linked(False), "Withdrawing worker evidence while the socket remains open")
            wait_until(lambda: not snapshot(admin)["agents"][0]["latest"]["peers"],
                       "Dropping withdrawn worker evidence")
            if "private" in agent.logs() or "private" in hub.logs():
                raise AssertionError("Sensitive service data was logged")
        verify_dual_stack_dedup(hub, admin)
        verify_reuseport_and_interface_switch(hub, admin)
        verify_ipv4_dedup_with_unrelated_ipv6_listeners(hub, admin)
        verify_failover_fault_isolation(hub, admin)
        verify_listener_transitions_and_backoff(hub, admin)
    print(STORY, "verified local discovery, inventory changes, service isolation and bounded requests")


if __name__ == "__main__":
    main()
