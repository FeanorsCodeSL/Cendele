from collections.abc import Callable
import json
import tempfile
from pathlib import Path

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
            with journal:
                print(json.dumps({"port": self.server.server_port, "client": self.client_address[0],
                                  "path": self.path, "model": model_name}), flush=True)
            if self.path == "/metrics":
                body = (
                    "process_start_time_seconds 1.8e+09\\n"
                    f'vllm:generation_tokens_total{{model_name="{model_name}",engine="0"}} 42\\n'
                    'vllm:num_requests_waiting{engine="0"} 0\\n'
                )
            else:
                body = json.dumps({"data": [{"id": model_name}]})
            payload = body.encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    return Handler

eth0_ip = sys.argv[1]
servers = [
    DualStackServer(("::", 8100), make_handler("DualStackV4")),
    DualStackServer(("::", 8102), make_handler("DualStackV6")),
    V6OnlyServer(("::", 8101), make_handler("IPv6Only")),
    ThreadingHTTPServer(("127.0.0.1", 8101), make_handler("IPv4Loopback")),
    ThreadingHTTPServer((eth0_ip, 8101), make_handler("IPv4Interface")),
]
for server in servers:
    threading.Thread(target=server.serve_forever, daemon=True).start()
print("ready", flush=True)
threading.Event().wait()
"""


def verify_dual_stack_dedup(hub: Hub, admin: Client) -> None:
    eth0_ip = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                     hub.network).strip()
    fixture = docker("run", "-d", "--network", "container:" + hub.network, "--entrypoint", "python3",
                     IMAGE, "-u", "-c", DUAL_STACK_FIXTURE, eth0_ip)
    try:
        wait_until(lambda: "ready" in docker("logs", fixture), "Waiting for dual-stack fixture")
        config = {
            "bindings": [
                {"ip": "127.0.0.1", "port": 8100},
                {"ip": eth0_ip, "port": 8100},
                {"ip": "::1", "port": 8102},
                {"ip": "127.0.0.1", "port": 8102},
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

            def ready() -> bool:
                agent_row = next((row for row in snapshot(admin)["agents"] if row["name"] == "Dual stack host"), None)
                latest = agent_row["latest"] if agent_row else None
                return bool(latest and latest["tick"] >= 2 and latest["services"])

            wait_until(ready, "Observing dual-stack and IPv6-only listeners", timeout=22)
            agent_row = next(row for row in snapshot(admin)["agents"] if row["name"] == "Dual stack host")
            services = [(s["endpoint"], s["names"]) for s in agent_row["latest"]["services"]]
            expected = [
                ("127.0.0.1:8100", ["DualStackV4"]),
                ("[::1]:8102", ["DualStackV6"]),
                ("[::1]:8101", ["IPv6Only"]),
                ("127.0.0.1:8101", ["IPv4Loopback"]),
                (f"{eth0_ip}:8101", ["IPv4Interface"]),
            ]
            if services != expected:
                raise AssertionError(f"Unexpected dual-stack deduplication: got {services}, expected {expected}")
            requests = [json.loads(line) for line in docker("logs", fixture).splitlines() if line != "ready"]
            for req in requests:
                if req["port"] == 8100 and eth0_ip in req["client"]:
                    raise AssertionError(f"Duplicate scrape reached dual-stack IPv4 binding: {req}")
                if req["port"] == 8102 and "127.0.0.1" in req["client"]:
                    raise AssertionError(f"Duplicate scrape reached dual-stack IPv4 binding behind IPv6: {req}")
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


def main() -> None:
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
                "scope": "0", "tokens": 42, "cache": 0.125, "waiting": 0, "first_count": 24,
                "buckets": [{"upper_seconds": 0.5, "count": 21}, {"upper_seconds": None, "count": 24}],
            }]:
                raise AssertionError("Unexpected typed metrics from the shared scrape")
            source.change("Original", "Alias", "Alias")
            alias = reading(admin, lambda s: s.get("names") == ["Original", "Alias"],
                            "Refreshing the unchanged model inventory")
            if primary(alias)["generation"] != initial["generation"]:
                raise AssertionError("An alias addition changed the run identity")
            calls = [r["path"] for r in source.requests() if r["port"] == 8000]
            boundaries = [i for i, path in enumerate(calls) if path == "/v1/models"]
            if boundaries != [1, 17] or alias["tick"] - original["tick"] != 15:
                raise AssertionError("Expected 15 metrics reads per inventory interval with no second scrape")

            source.change("Replacement", "Replica")
            replaced = reading(admin, lambda s: s.get("names") == ["Replacement", "Replica"],
                               "Detecting a model change before the scheduled refresh")
            if primary(replaced)["generation"] == initial["generation"] or replaced["tick"] >= alias["tick"] + 15:
                raise AssertionError("The model change did not refresh the service promptly")
            if "Replica" not in admin.request("/").expect(200).text:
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
            if stopped["tick"] <= missing["tick"] or "Service unavailable" not in admin.request("/").expect(200).text:
                raise AssertionError("Withdrawal did not leave a warning alongside fresh hardware")
            with worker_connection(hub, agent) as connection:
                def linked(worker: bool = True, after: int = 0) -> bool:
                    row = snapshot(admin)["agents"][0]["latest"]
                    expected = dict(connection.peer, worker=worker)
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
    print(STORY, "verified local discovery, inventory changes, service isolation and bounded requests")


if __name__ == "__main__":
    main()
