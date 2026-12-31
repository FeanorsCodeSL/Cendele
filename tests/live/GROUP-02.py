import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

from agents import report, snapshot
from chromium import Browser, dashboard
from hub import Hub, installation, native_arch, wait_until
from overview import Reporter
from web import Client

STORY = "STORY:GROUP-02"
OUTPUT = Path(".artifacts/GROUP-02")
HEAD, NORTH, SOUTH = NODES = ("Orion", "Lyra", "Vega")
ATLAS = {"endpoint": "127.0.0.1:8000", "kind": "vllm", "coordination": 29501, "names": ["Atlas"]}
BIRCH = {"endpoint": "127.0.0.1:30000", "kind": "sglang", "coordination": 50000, "names": ["Birch"]}
CEDAR = {"endpoint": "127.0.0.1:8080", "kind": "vllm", "names": ["Cedar"]}
RATES = {"Atlas": 42, "Birch": 26, "Cedar": 7}
GROUPS = {"Atlas": (HEAD, [NORTH, SOUTH]), "Birch": (SOUTH, [NORTH])}


def address(name: str) -> str:
    return f"10.1.1.{1 + NODES.index(name)}"


def connections() -> dict[str, list[dict]]:
    sockets = {name: [] for name in NODES}
    for model, (head, workers) in GROUPS.items():
        source = ATLAS if model == "Atlas" else BIRCH
        for worker in workers:
            local = {"ip": address(worker), "port": 40000 + len(sockets[worker])}
            remote = {"ip": address(head), "port": source["coordination"]}
            for name, near, far in ((worker, local, remote), (head, remote, local)):
                sockets[name].append({"local_ip": near["ip"], "local_port": near["port"], "remote_ip": far["ip"],
                                      "remote_port": far["port"], "worker": True, "kind": source["kind"]})
    return sockets


def stream(hub: Hub, reporters: dict[str, Reporter], second: Event, stop: Event) -> None:
    sockets = connections()
    started = time.monotonic()
    tick = 0
    while not stop.is_set():
        tick += 1
        running = {HEAD: [ATLAS], NORTH: [CEDAR] if second.is_set() else [], SOUTH: [BIRCH]}
        for name, node in reporters.items():
            services = [{**source, "generation": source["names"][0].lower(), "available": True,
                         "engines": [{"scope": "0", "tokens": tick * RATES[source["names"][0]],
                                      "running": 1, "waiting": 0}]}
                        for source in running[name]]
            sample = report(node.generation, tick, timestamp=int(time.time()), services=services, peers=sockets[name])
            sample["addresses"] = [address(name)]
            node.credential.send(hub, sample).expect(204)
        stop.wait(max(0, started + tick - time.monotonic()))


def capture(browser: Browser, admin: Client, label: str, *models: str) -> dict:
    observation = {}

    def ready() -> bool:
        current = snapshot(admin)
        names = {node["id"]: node["name"] for node in current["agents"]}
        rows = {row["model"]: row for row in current["membership"]}
        totals = current["inference"]["totals"]
        if set(rows) != set(models) or totals["tokens_per_second"] != sum(RATES[model] for model in models):
            return False
        for model, row in rows.items():
            head, workers = GROUPS.get(model, (NORTH, []))
            if row["status"] != ("inferred" if workers else "independent") or not row["eligible"]:
                return False
            if (names[row["head"]], sorted(names[id] for id in row["workers"])) != (head, sorted(workers)):
                raise AssertionError(f"{model} is attributed to the wrong Sparks")
        observation.update(slot=current["now"], boot=current["boot"], tokens_per_second=totals["tokens_per_second"],
                           groups={model: rows[model]["revision"] for model in GROUPS},
                           statuses={model: row["status"] for model, row in rows.items()})
        return panel(browser) == expected_panel()

    wait_until(ready, f"Waiting for {', '.join(models)}", timeout=20)
    browser.script('document.querySelector("#membership").scrollIntoView({block: "center"})')
    browser.screenshot(OUTPUT / f"{label}.png")
    return observation


def panel(browser: Browser) -> list[tuple[str, list[str]]]:
    cards = browser.script("""
        return [...document.querySelectorAll("#membership [data-match]")].filter(card => card.getClientRects().length)
            .map(card => [card.dataset.match, ...[...card.querySelectorAll("p")].map(line => line.innerText)].join(" | "))
    """)
    parts = [card.partition(" | Workers · ") for card in cards]
    return sorted((source, sorted(workers.split(", "))) for source, _, workers in parts)


def expected_panel() -> list[tuple[str, list[str]]]:
    return sorted((f"inferred | {head} · {source['endpoint']}", sorted(workers))
                  for source, (head, workers) in ((ATLAS, GROUPS["Atlas"]), (BIRCH, GROUPS["Birch"])))


def selected(browser: Browser, moment: dict) -> list[dict]:
    browser.visit(f"/?at={moment['boot']}.{moment['slot']}")
    wait_until(lambda: browser.script("return window.cendele?.history?.selected") == moment["slot"]
               and panel(browser) == expected_panel(), "Waiting for the groups at the selected second")
    rows = browser.script("""
        const {snapshot, history} = window.cendele
        return snapshot.agents.flatMap(({id}) => history.point(id, history.selected).membership.filter(row => row.head === id))
            .map(({model, status, eligible}) => ({model, status, eligible}))
    """)
    browser.screenshot(OUTPUT / "selected.png")
    return sorted(rows, key=lambda row: row["model"])


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser:
            admin = Client(hub)
            admin.sign_in()
            reporters = {name: Reporter.register(admin, name) for name in NODES}
            browser.sign_in(hub)
            second, stop = Event(), Event()
            with ThreadPoolExecutor(max_workers=1) as pool:
                feed = pool.submit(stream, hub, reporters, second, stop)
                try:
                    alone = capture(browser, admin, "groups", "Atlas", "Birch")
                    second.set()
                    busy = capture(browser, admin, "second-engine", "Atlas", "Birch", "Cedar")
                    second.clear()
                    after = capture(browser, admin, "stopped", "Atlas", "Birch")
                    if not alone["groups"] == busy["groups"] == after["groups"]:
                        raise AssertionError("Starting or stopping another engine disturbed a group")
                    past = selected(browser, busy)
                    if past != [{"model": "Atlas", "status": "inferred", "eligible": True},
                                {"model": "Birch", "status": "inferred", "eligible": True},
                                {"model": "Cedar", "status": "independent", "eligible": True}]:
                        raise AssertionError(f"Unexpected groups at the selected second {past}")
                finally:
                    stop.set()
                    feed.result()
            browser.record(
                hub, OUTPUT, story=STORY, readings=[alone, busy, after], selected=past,
                inputs="Authenticated synthetic reports from three Sparks once a second. A vLLM group on port 29501 "
                       "and an SGLang group on port 50000 share two Sparks while a second vLLM starts and stops.",
                pending="Comparison with physical vLLM, SGLang and TensorFold groups on shared Sparks",
            )


if __name__ == "__main__":
    main()
