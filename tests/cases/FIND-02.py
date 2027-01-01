import json
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from unittest import TestCase

from agents import NativeAgent, snapshot
from engines import HUB, Engines, engine_host, forbidden, reporting_agent, spark_network
from hub import Hub, docker, installation, native_arch, wait_until
from web import Client

STORY = "STORY:FIND-02"
OUTPUT = Path(".artifacts/FIND-02")
SECRET = "sk-private-start-command"
STANDARD = "127.0.0.1:8000"


def local(port: int) -> str:
    return f"127.0.0.1:{port}"


def verify_question_counts(questions: list[dict], tick: int) -> None:
    for port in {row["port"] for row in questions}:
        listeners = [row["pid"] for row in questions if row["port"] == port]
        if len(listeners) - len(set(listeners)) > tick // 15:
            raise AssertionError(f"Too many retries on port {port} in {tick} ticks, listener PIDs {listeners}")


def verify_refusal_retry(port: int, points: list[dict], questions: list[dict]) -> None:
    answers = [row for row in questions if row["port"] == port]
    refusals = sum(row["owner"] is None for row in answers)
    if len({row["pid"] for row in answers}) != 1 or not 0 < refusals < len(answers):
        raise AssertionError(f"Expected refusal and retry on the same listener at port {port}: {answers}")
    reports = [point["observation"] for point in points if point.get("observation")]
    history = [(row["tick"], service) for row in reports for service in row["services"]
               if service["endpoint"] == local(port)]
    if not history:
        raise AssertionError(f"No stored reports for port {port}")
    start = history[0][0]
    for offset, (tick, service) in enumerate(history):
        if tick != start + offset:
            raise AssertionError(f"Interrupted history on port {port} at tick {tick}")
        if service.get("limited") == "denied" and not service["available"] and not service.get("kind"):
            continue
        if tick != start + 15 * refusals or service.get("kind") != "llamacpp" or not service["available"]:
            raise AssertionError(f"Unexpected retry on port {port} after {refusals} refusals from tick {start}: {tick}")
        return
    raise AssertionError(f"No retry of a stable refusal on port {port}")


def verify_retry_controls() -> None:
    check = TestCase()
    first = {"port": 9302, "pid": 25, "owner": None}
    retry = {**first, "owner": "llamacpp"}
    verify_question_counts([first, {**first, "pid": 26}, {**first, "pid": 27}], 3)
    with check.assertRaises(AssertionError):
        verify_question_counts([first, first], 3)
    with check.assertRaises(AssertionError):
        verify_question_counts([first, first, {**first, "pid": 26}, {**first, "pid": 26}], 20)

    def history(interval: int) -> list[dict]:
        denied = {"endpoint": local(9302), "available": False, "limited": "denied"}
        named = {"endpoint": local(9302), "available": True, "kind": "llamacpp"}
        return [{"observation": {"tick": tick, "services": [service]}}
                for tick, service in enumerate([denied] * interval + [named, named], 4)]

    verify_refusal_retry(9302, history(15), [first, retry])
    verify_refusal_retry(9302, history(30), [first, first, retry])
    for interval in (1, 14, 16):
        with check.assertRaises(AssertionError):
            verify_refusal_retry(9302, history(interval), [first, retry])
    with check.assertRaises(AssertionError):
        verify_refusal_retry(9302, history(15), [first, {**retry, "pid": 26}])


class Spark:
    def __init__(self, hub: Hub, admin: Client, engines: Engines, agent: NativeAgent, name: str):
        self.hub, self.admin, self.engines, self.agent, self.name = hub, admin, engines, agent, name

    def row(self) -> dict:
        return next(row for row in snapshot(self.admin)["agents"] if row["name"] == self.name)

    def latest(self) -> dict:
        return self.row()["latest"] or {"tick": 0, "services": [], "measurements": {}}

    def services(self) -> dict[str, dict]:
        return {service["endpoint"]: service for service in self.latest()["services"]}

    def expect(self, check: Callable[[dict[str, dict]], bool], description: str, timeout: int = 25) -> dict[str, dict]:
        found: dict[str, dict] = {}

        def ready() -> bool:
            found.clear()
            found.update(self.services())
            return check(found)

        try:
            wait_until(ready, description, timeout=timeout)
        except (TimeoutError, KeyError) as error:
            raise AssertionError(f"{self.name}: {description}. Last services {found}. "
                                 f"Requests {self.engines.requests()[-20:]}") from error
        return found

    def after(self, ticks: int) -> int:
        start = self.latest()["tick"]
        wait_until(lambda: self.latest()["tick"] >= start + ticks, f"Waiting {ticks} readings", timeout=ticks + 15)
        return start

    def expect_stopped(self, start: int, *endpoints: str) -> None:
        expected = set(endpoints)

        def retired() -> bool:
            sample = self.latest()
            return expected.issubset(sample.get("stopped", []))

        try:
            wait_until(retired, f"Confirming departure of {endpoints}", timeout=65)
        except TimeoutError as error:
            sample = self.latest()
            raise AssertionError(f"{self.name}: still waiting for {endpoints}, stopped {sample.get('stopped')}, "
                                 f"services {sample['services']}") from error
        samples = [point["observation"] for point in self.row()["points"] if point.get("observation")]
        for endpoint in expected:
            stopped = [sample for sample in samples if sample["tick"] >= start and endpoint in sample.get("stopped", [])]
            if not stopped or stopped[0]["tick"] - start < 30:
                raise AssertionError(f"{endpoint} retired before 30 seconds or lost its stop report")
            if any(row["endpoint"] == endpoint for sample in stopped for row in sample["services"]):
                raise AssertionError(f"{endpoint} was reported as both stopped and current")

    def uninterrupted(self, endpoint: str, start: int) -> None:
        observations = [point["observation"] for point in self.row()["points"] if point.get("observation")]
        ticks = [row["tick"] for row in observations if row["tick"] >= start]
        if ticks != list(range(start, ticks[-1] + 1)):
            raise AssertionError(f"{self.name} missed a report: {ticks}")
        services = [next((s for s in row["services"] if s["endpoint"] == endpoint), {}) for row in observations
                    if row["tick"] >= start]
        if not all(service.get("available") for service in services) or len({s["generation"] for s in services}) != 1:
            raise AssertionError(f"{self.name}: {endpoint} was disturbed: {services}")

    def paths(self, port: int, since: float = 0) -> list[str]:
        return [row["path"] for row in self.engines.requests() if row["port"] == port and row["at"] >= since]

    def verify_requests(self) -> None:
        requests = self.engines.requests()
        if found := forbidden(requests):
            raise AssertionError(f"{self.name} sent forbidden requests: {found}")
        unrelated = [row for row in requests if row["kind"] == "unrelated" and row["path"] != "connection"]
        if unrelated:
            verify_question_counts(unrelated, self.latest()["tick"])
        for text in (self.agent.logs(), self.hub.logs(), str(self.row())):
            if SECRET in text:
                raise AssertionError("A start command left the agent")


def facts(service: dict) -> tuple:
    return service.get("kind"), service["available"], service["names"], service.get("limited")


def engine(service: dict) -> dict:
    return service["engines"][0] if len(service["engines"]) == 1 else {}


def verify_every_engine_is_found(spark: Spark) -> None:
    host = spark.engines
    host.start("unrelated", 9050, "vllm", "serve", "--port-of-vllm", "8000")
    host.start("vllm", 9001, "--api-key", SECRET, "--master-port", "29511", "--master-addr", "10.0.0.1")
    host.start("sglang", 9002)
    host.start("tensorfold", 9003)
    host.start("llama-server", 9004, "--api-key", SECRET)
    host.start("trtllm-serve", 9005)
    host.start("ollama", 11434, runners=[9106], models=["hf.co/org/tiny:q4"])
    host.start("vllm", 9051, "--headless", "--master-port", "9003", "--master-addr", "10.0.0.1")
    expected = {9001: "vllm", 9002: "sglang", 9003: "tensorfold", 9004: "llamacpp", 9005: "trtllm", 11434: "ollama"}
    found = spark.expect(lambda s: all(local(port) in s and s[local(port)]["available"] and s[local(port)]["names"]
                                       and engine(s[local(port)]).get("running") for port in expected),
                         "Finding six engines at ports of their own")
    names = {port: ["org/tiny:q4"] if kind == "ollama" else ["Acorn-" + kind] for port, kind in expected.items()}
    for port, kind in expected.items():
        if facts(found[local(port)]) != (kind, True, names[port], None):
            raise AssertionError(f"Unexpected {kind}: {found[local(port)]}")
    if set(found) != {local(port) for port in expected}:
        raise AssertionError(f"Unexpected services {sorted(found)}")
    if found[local(9001)].get("coordination") != 29511 or "coordination" in found[local(9004)]:
        raise AssertionError("The group port was not taken from the start command")
    if "tokens" in engine(found[local(9005)]) or "completed" not in engine(found[local(9005)]):
        raise AssertionError("Finished tokens were sent as live tokens")
    start = spark.after(2)
    host.stop(9002)
    stopped = spark.expect(lambda s: s[local(9002)].get("missing_seconds", 0) >= 3, "Noticing the stopped engine")
    if facts(stopped[local(9002)]) != ("sglang", False, [], None) or stopped[local(9002)]["engines"]:
        raise AssertionError(f"The stopped engine kept its readings: {stopped[local(9002)]}")
    host.start("trtllm-serve", 9002)
    taken = spark.expect(lambda s: s[local(9002)]["available"] and engine(s[local(9002)]), "Finding the next engine at the same address")
    if taken[local(9002)]["kind"] != "trtllm" or taken[local(9002)]["generation"] == found[local(9002)]["generation"]:
        raise AssertionError(f"Another engine inherited an address: {taken[local(9002)]}")
    for port in (9001, 9003, 9004, 9005, 11434):
        spark.uninterrupted(local(port), start)
    if spark.paths(9050) or spark.paths(9051):
        raise AssertionError("An unrelated listener was contacted")


def verify_limited_engines(spark: Spark) -> None:
    host = spark.engines
    refusal = {path: 401 for path in ("/v1/loads", "/metrics", "/v1/models", "/slots", "/prometheus/metrics")}
    host.start("sglang", 9201, metrics="")
    host.start("sglang", 9202, version="0.5.4")
    host.start("trtllm-serve", 9203, metrics="")
    host.start("llama-server", 9204, "--no-slots")
    host.start("llama-server", 9205, "--sleep-idle-seconds", "60")
    host.start("sglang", 9206, status=refusal)
    host.start("trtllm-serve", 9207, status={path: 403 for path in refusal})
    limits = {9201: "metrics-off", 9202: "upgrade", 9203: "metrics-off", 9204: "slots-off", 9205: "sleep-enabled",
              9206: "denied", 9207: "denied"}
    found = spark.expect(lambda s: all(s.get(local(port), {}).get("limited") == limit for port, limit in limits.items()),
                         "Naming why readings are missing")
    kinds = {9201: "sglang", 9202: "sglang", 9203: "trtllm", 9204: "llamacpp", 9205: "llamacpp", 9206: "sglang", 9207: "trtllm"}
    for port, limit in limits.items():
        names = [] if limit == "denied" else ["Acorn-" + kinds[port]]
        if facts(found[local(port)]) != (kinds[port], True, names, limit):
            raise AssertionError(f"Unexpected limited engine {found[local(port)]}")
    if [engine(found[local(port)]) for port in (9201, 9202)] != [{"scope": "service", "running": 2, "waiting": 1, "cache": 0.5}] * 2:
        raise AssertionError("SGLang without metrics lost its loads")
    start = spark.after(17)
    for port in limits:
        spark.uninterrupted(local(port), start)
    for port in (9202, 9206):
        if any("metrics" in path for path in spark.paths(port)):
            raise AssertionError("An SGLang of an unknown or older version was asked for metrics")
    if set(spark.paths(9205)) != {"/v1/models"} or set(spark.paths(9204)) != {"/v1/models"}:
        raise AssertionError("A sleeping model or closed slots were read")
    for port in (9203, 9204, 9205, 9206, 9207):
        if len(paths := spark.paths(port)) > 2 * (2 + spark.latest()["tick"] // 15):
            raise AssertionError(f"Port {port} was asked too often: {paths}")
    host.change(9201)
    enabled = spark.expect(lambda s: "tokens" in engine(s[local(9201)]), "Reading metrics once they are on")
    if enabled[local(9201)].get("limited"):
        raise AssertionError("The hint remained after the metrics were on")


ALLOWED = [{"ip": "127.0.0.1", "port": port} for port in range(9301, 9306)] + [
    {"ip": "127.0.0.1", "port": 9306, "kind": "trtllm"}, {"ip": "127.0.0.1", "port": 9307}]


def verify_allowed_addresses(spark: Spark) -> None:
    host = spark.engines
    host.start("trtllm-serve", 8000)
    host.start("vllm", 9301)
    host.start("unrelated", 9302, status={"/v1/models": 401})
    host.start("unrelated", 9303, body={"/v1/models": '{"data":[{"id":"A"'})
    host.start("llama-server", 9304)
    host.start("vllm", 9305, metrics="/v1/metrics")
    host.start("trtllm-serve", 9306, status={"/v1/models": 403})
    host.start("unrelated", 9307, status={"/v1/models": 403})
    host.start("sglang", 9308)
    found = spark.expect(lambda s: len(s) == 8 and all(s[local(port)]["available"] for port in (8000, 9301, 9304, 9305, 9306)),
                         "Identifying the allowed addresses by their answer")
    expected = {8000: ("trtllm", None), 9301: ("vllm", None), 9304: ("llamacpp", "unconfirmed"), 9305: ("nim-vllm", None),
                9306: ("trtllm", None), 9302: (None, "denied"), 9303: (None, "denied"), 9307: (None, "denied")}
    for port, (kind, limit) in expected.items():
        service = found[local(port)]
        if (service.get("kind"), service.get("limited"), service["available"]) != (kind, limit, limit != "denied"):
            raise AssertionError(f"Unexpected identification of {port}: {service}")
    for port in (9302, 9303):
        host.change(port, owner="llamacpp")
    start = spark.after(2)
    for program, kind in (("trtllm-serve", "trtllm"), ("vllm", "vllm"), ("trtllm-serve", "trtllm")):
        previous = spark.services()[local(9301)]["generation"]
        host.swap(9301, program)
        spark.expect(lambda s: s[local(9301)]["available"] and s[local(9301)]["kind"] == kind and
                     s[local(9301)]["generation"] != previous, "Identifying the engine that took over at once")
    host.swap(9307, "vllm")
    spark.expect(lambda s: s[local(9307)]["available"] and s[local(9307)]["kind"] == "vllm",
                 "Identifying an engine at a refused address without waiting for the retry", timeout=8)
    previous = spark.services()[local(9307)]["generation"]
    host.swap(9307, "unrelated", status={"/v1/models": 403})
    refused = spark.expect(lambda s: s[local(9307)].get("limited") == "denied", "Forgetting the engine that left an address")
    if "kind" in refused[local(9307)] or refused[local(9307)]["generation"] == previous:
        raise AssertionError(f"An unidentified program kept the name of an engine: {refused[local(9307)]}")
    for port in (8000, 9305, 9306):
        spark.uninterrupted(local(port), start)
    if set(spark.paths(9304)) != {"/v1/models"}:
        raise AssertionError("Slots were read without knowing the start command")
    if any(spark.paths(port) for port in (9308,)):
        raise AssertionError("An address outside the allowed ones was contacted")
    spark.after(12)
    points = spark.row()["points"]
    questions = [row for row in host.requests() if row["path"] == "/v1/models"]
    for port in (9302, 9303):
        verify_refusal_retry(port, points, questions)
    before = spark.services()
    start = spark.latest()["tick"]
    host.stop(8000)
    host.stop(9301)
    spark.expect_stopped(start, STANDARD, local(9301))
    remaining = spark.services()
    if set(remaining) != set(before) - {STANDARD, local(9301)} or remaining[local(9307)].get("limited") != "denied":
        raise AssertionError(f"A running service disappeared or lost its warning: {remaining}")
    host.start("vllm", 9301, models=["Elm"])
    returned = spark.expect(lambda s: s.get(local(9301), {}).get("names") == ["Elm"], "Rediscovering a configured address")
    if returned[local(9301)]["generation"] == before[local(9301)]["generation"] or STANDARD in returned:
        raise AssertionError("A restarted service reused its generation or restored another server")


def verify_runners(spark: Spark) -> None:
    host, address = spark.engines, spark.engines.address()
    first, second, router, slow = local(11434), f"{address}:11434", local(9404), local(9405)
    host.start("ollama", 11434, runners=[9411, 9412], models=["b:1", "a:1"])
    bindings = ("127.0.0.1", address, "0.0.0.0", "::")
    if json.loads(host.run("listeners", "11434", *bindings)) != ["127.0.0.1"]:
        raise AssertionError("A loopback listener satisfied another address or family")
    host.install(address, 1200, runners=[9421], models=["c:1"])
    if json.loads(host.run("listeners", "11434", *bindings)) != ["127.0.0.1", address]:
        raise AssertionError("Both installations must be listening on their own addresses")
    host.start("llama-server", 9404, runners=[9441], models=["Routed"])
    host.start("vllm", 9405)
    host.start("vllm", 9406, metrics="/v1/metrics")
    host.start("sglang", 9407, metrics="/v1/metrics")
    found = spark.expect(lambda s: all(s.get(endpoint, {}).get("available") for endpoint in (first, second, router, slow, local(9406), local(9407)))
                         and len(s[first]["engines"]) == 2 and engine(s[second]).get("running") and engine(s[router]).get("running"),
                         "Reading every runner through its own installation")
    if [found[local(port)]["kind"] for port in (9406, 9407)] != ["nim-vllm", "nim-sglang"]:
        raise AssertionError(f"NIM was not recognised by its metrics path: {found}")
    if len(found) != 6 or [row["scope"] for row in found[first]["engines"]] != ["1", "2"]:
        raise AssertionError(f"A runner was shown apart from its service: {found}")
    if [found[endpoint]["names"] for endpoint in (first, second, router)] != [["a:1", "b:1"], ["c:1"], ["Routed"]]:
        raise AssertionError("Loaded models were not named once")
    start = spark.after(2)
    host.change(11434, address, runners=[9422], models=["d:1"])
    replaced = spark.expect(lambda s: s[second]["names"] == ["d:1"] and engine(s[second]).get("running"),
                            "Following a replaced runner")
    if replaced[second]["generation"] == found[second]["generation"]:
        raise AssertionError("A replaced runner continued the count of another")
    host.change(9405, delay={"/metrics": 2})
    spark.expect(lambda s: s[slow].get("missing_seconds", 0) >= 3, "Withholding a slow engine")
    spark.expect(lambda s: s[slow].get("missing_seconds", 0) >= 32, "Keeping the live but slow engine visible", timeout=48)
    for endpoint in (first, router):
        spark.uninterrupted(endpoint, start)
    if spark.latest()["measurements"].get("memory_available") is None:
        raise AssertionError("A slow engine suppressed the hardware readings")


def verify_containers(spark: Spark, network: str) -> None:
    host = spark.engines
    shared = ("--pid", "container:" + host.container)
    published = {8100: {}, 8101: {"rate": 0}, 8102: {"rate": 0}, 8103: {"rate": 0}, 8106: {}}
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=8) as pool:
        def container(port: int) -> Engines:
            engines = stack.enter_context(engine_host(network, *shared))
            if port == 8106:
                host.publish(8000, engines)
                host.publish(port, engines)
                host.run("cold-proxy", "8000")
                if json.loads(host.run("listeners", "8000", "0.0.0.0", "::", "::1")) != ["0.0.0.0", "::"]:
                    raise AssertionError("Both proxy listeners must survive an early refusal")
            if port in published:
                engines.start("vllm", 8000, "--host", "0.0.0.0", user=2000, models=[f"Model-{port}"], **published[port])
            else:
                engines.start("unrelated", 8000, "vllm", "serve", user=2000)
            if port != 8106:
                host.publish(port, engines)
            return engines

        shown = {port: local(8000 if port == 8106 else port) for port in published}
        ports = [*published, 8104, 8108]
        containers = dict(zip(ports, pool.map(container, ports)))
        linked = stack.enter_context(engine_host("none", *shared, "--cap-add", "NET_ADMIN"))
        host.run("bridge", "10.98.7.1", docker("logs", linked.container).split()[1])
        linked.run("configure", "engine", "10.98.7.2")
        linked.install("0.0.0.0", 0, runners=[9511], models=["e:1"])
        host.start("ollama", 11434, models=[])
        direct = "10.98.7.2:11434"
        found = spark.expect(lambda s: all(s.get(endpoint, {}).get("available")
                                           for endpoint in (*shown.values(), local(11434), direct)),
                             "Reaching engines in containers by published and by direct address", timeout=40)
        if len(found) != 7:
            raise AssertionError(f"An unrelated container was shown: {sorted(found)}")
        for port in published:
            if facts(found[shown[port]]) != ("vllm", True, [f"Model-{port}"], None):
                raise AssertionError(f"Unexpected published engine: {found[shown[port]]}")
        if [engine(found[local(port)])["tokens"] for port in (8101, 8102, 8103)] != [0, 0, 0]:
            raise AssertionError("A model that generates no text lost its zero")
        if facts(found[direct]) != ("ollama", True, ["e:1"], "runner-unreachable"):
            raise AssertionError(f"Unexpected engine at a container address: {found[direct]}")
        if facts(found[local(11434)]) != ("ollama", True, [], None) or \
                engine(found[local(11434)]) != {"scope": "service", "tokens": 0, "running": 0}:
            raise AssertionError(f"An idle installation is not idle: {found[local(11434)]}")
        start = spark.after(2)
        linked.stop(11434)
        containers[8106].stop(8000)
        spark.expect(lambda s: all(s[endpoint].get("missing_seconds", 0) >= 3 for endpoint in (direct, shown[8106])),
                     "Noticing stopped container engines")
        spark.expect_stopped(start, direct, shown[8106])
        containers[8106].start("vllm", 8000, "--host", "0.0.0.0", user=2000, models=["Elm"])
        returned = spark.expect(lambda s: s.get(shown[8106], {}).get("names") == ["Elm"],
                                "Discovering the replacement behind the same proxy")
        if returned[shown[8106]]["generation"] == found[shown[8106]]["generation"] or direct in returned:
            raise AssertionError("Container restart restored old readings or a stopped neighbor")
        for port in (8100, 8101, 8102, 8103, 11434):
            spark.uninterrupted(local(port), start)
        if any(containers[port].requests() for port in (8104, 8108)):
            raise AssertionError("A container without an engine was contacted")
        requests = [row for engines in (linked, *containers.values()) for row in engines.requests()]
        if forbidden(requests) or any(row["port"] == 9511 for row in requests):
            raise AssertionError(f"Unexpected requests to a container: {requests}")


def run_scenario(hub: Hub, network: str, directory: Path, name: str, scenario: Callable[[Spark], None],
                 options: tuple[str, ...] = (), bindings: list[dict] | None = None, processes: bool = True) -> float:
    started = time.monotonic()
    admin = Client(hub)
    admin.sign_in()
    with (engine_host(network, *options) as engines,
          reporting_agent(admin, engines, name, directory, bindings, processes=processes) as agent):
        spark = Spark(hub, admin, engines, agent, name)
        scenario(spark)
        spark.verify_requests()
    return time.monotonic() - started


def main() -> None:
    verify_retry_controls()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub, tempfile.TemporaryDirectory(dir=OUTPUT) as folder:
        hub.init(HUB)
        hub.start()
        with spark_network(hub) as network, ThreadPoolExecutor(max_workers=5) as pool:
            scenarios = {
                "Mixed engines": pool.submit(run_scenario, hub, network, Path(folder), "Mixed engines", verify_every_engine_is_found),
                "Limited engines": pool.submit(run_scenario, hub, network, Path(folder), "Limited engines", verify_limited_engines),
                "Allowed addresses": pool.submit(run_scenario, hub, network, Path(folder), "Allowed addresses",
                                                 verify_allowed_addresses, bindings=ALLOWED, processes=False),
                "Runners": pool.submit(run_scenario, hub, network, Path(folder), "Runners", verify_runners),
                "Containers": pool.submit(run_scenario, hub, network, Path(folder), "Containers",
                                          lambda spark: verify_containers(spark, network), options=("--cap-add", "NET_ADMIN")),
            }
            failures = []
            for name, scenario in scenarios.items():
                if error := scenario.exception():
                    failures.append(f"{name}: {error!r}")
                else:
                    print(f"{name} verified in {scenario.result():.0f} s", flush=True)
            if failures:
                raise AssertionError("\n".join(failures))
    print(STORY, "verified engine discovery, identification before reading, runners, containers and refused addresses")


if __name__ == "__main__":
    main()
