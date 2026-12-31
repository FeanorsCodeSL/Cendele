import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import Iterator

from agents import report, snapshot
from chromium import Browser, dashboard
from hub import Hub, installation, native_arch, wait_until
from overview import LEFT, Reporter, capture, models, press, screen, viewport
from performance import served
from web import Client

STORY = "STORY:VIEW-02"
OUTPUT = Path(".artifacts/VIEW-02")
NAMES = ("Mithril", "Galvorn", "Ithildin")
CROWD = (8, 8, 8, 6)
AVERAGED = "TensorRT-LLM · 127.0.0.1:8355"
GROUPED = "vLLM · 127.0.0.1:8000"
SLOTS = "llama.cpp · 127.0.0.1:9931"


def mixed(tick: int, index: int) -> tuple[list[dict], list[dict]]:
    link = {"local_ip": f"10.1.1.{index}", "local_port": 29501 if index == 1 else 51000,
            "remote_ip": f"10.1.1.{3 - index}", "remote_port": 51000 if index == 1 else 29501, "worker": index == 2}
    if index == 1:
        arrivals = {"first_count": 2 * tick, "buckets": [{"upper_seconds": 0.1, "count": tick},
                                                        {"upper_seconds": 0.5, "count": 2 * tick},
                                                        {"upper_seconds": None, "count": 2 * tick}]}
        engine = {"scope": "0", "tokens": 42 * tick, "running": 2, "waiting": 3, "cache": 0.625, **arrivals}
        return [served("vllm", 8000, engine)], [link]
    if index == 2:
        engine = {"scope": "0", "completed": 60 * (tick // 4), "running": 1, "waiting": 0, "cache": 0.25}
        return [served("trtllm", 8355, engine)], [link]
    return [served("llamacpp", 9931, {"scope": "0", "tokens": 26 * tick, "running": 1})], []


def crowded(tick: int, index: int) -> tuple[list[dict], list[dict]]:
    return [served("vllm", 8000 + 100 * port, {"scope": "0", "tokens": (12 + 9 * port + 4 * index) * tick,
                                               "running": 1, "waiting": 0, "cache": 0.5})
            for port in range(CROWD[index - 1])], []


def send(hub: Hub, node: Reporter, index: int, tick: int, crowd: bool) -> None:
    if index == 3 and 68 <= tick <= 70:
        return
    services, peers = crowded(tick, index) if crowd else mixed(tick, index) if index <= 3 else ([], [])
    sample = report(node.generation, tick, timestamp=int(time.time()), services=services, peers=peers,
                    measurements={"memory_available": 40 << 30, "memory_total": 128 << 30, "gpu_pct": 70})
    sample["addresses"] = [f"10.1.1.{index}"]
    node.credential.send(hub, sample).expect(204)


def stream(hub: Hub, nodes: list[Reporter], crowd: Event, stop: Event) -> None:
    started = time.monotonic()
    tick = 0
    with ThreadPoolExecutor(max_workers=len(nodes)) as pool:
        while not stop.is_set():
            tick += 1
            crowding = crowd.is_set()
            sent = [pool.submit(send, hub, node, index, tick, crowding) for index, node in enumerate(nodes, 1)]
            for report_sent in sent:
                report_sent.result()
            remaining = started + tick - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Test reporters missed their one-second schedule")
            stop.wait(remaining)


@contextmanager
def reporting(hub: Hub, nodes: list[Reporter]) -> Iterator[Event]:
    crowd, stop = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(stream, hub, nodes, crowd, stop)
        try:
            yield crowd
        finally:
            stop.set()
            running.result()


def by_engine(browser: Browser) -> dict:
    return {row["engine"]: row for row in models(browser)["rows"]}


def fits(browser: Browser, width: int, name: str) -> None:
    viewport(browser, width)
    if models(browser)["content"] > width:
        raise AssertionError(f"The overview overflows a {width} pixel screen")
    capture(browser, OUTPUT / f"{name}-{width}.png")


def expect(actual: object, expected: object) -> None:
    if actual != expected:
        raise AssertionError(f"Expected {expected}, saw {actual}")


def follow(browser: Browser) -> dict:
    wait_until(lambda: by_engine(browser).get(AVERAGED, {}).get("speed", "").startswith("15 tokens/s"),
               "Waiting for a full minute of averaged speed", timeout=80)
    wait_until(lambda: by_engine(browser)[SLOTS]["speed"] == "26 tokens/s" and
               by_engine(browser)[SLOTS]["path"].count("M") == 2, "Waiting for a gap in one line", timeout=30)
    view = models(browser)
    rows = {row["engine"]: row for row in view["rows"]}
    expect(view["figures"], {"tokens_per_second": "68 tokens/s", "running": "4 requests", "waiting": "3 requests"})
    expect("leaves out 1 service that gives only a one-minute average" in view["note"], True)
    expect([name for name, _ in rows[GROUPED]["sparks"]], ["Mithril", "Galvorn"])
    expect(rows[AVERAGED]["average"], rows[AVERAGED]["path"])
    expect(rows[SLOTS]["waiting"], "Not reported")
    for width in (1376, 390):
        fits(browser, width, "three")
    viewport(browser, 1376)
    for _ in range(30):
        press(browser, LEFT)
        if by_engine(browser)[SLOTS]["speed"] == "Gap":
            break
    selected = models(browser)
    expect({row["engine"]: row["speed"] for row in selected["rows"]}[SLOTS], "Gap")
    expect("Selected" in screen(browser)["time"], True)
    for width in (1376, 390):
        fits(browser, width, "selected-gap")
    viewport(browser, 1376)
    browser.click("#back-live")
    return {"live": {key: view[key] for key in ("figures", "note")},
            "rows": {name: {key: row[key] for key in ("name", "speed", "running", "waiting", "first_token", "cache")}
                     for name, row in rows.items()}, "selected": selected["note"]}


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser:
            admin = Client(hub)
            admin.sign_in()
            nodes = [Reporter.register(admin, name) for name in (*NAMES, "Anglachel")]
            browser.sign_in(hub)
            before = snapshot(admin)["now"]
            wait_until(lambda: snapshot(admin)["now"] > before, "Aligning the reporters to a new Hub second")
            with reporting(hub, nodes) as crowd:
                evidence = follow(browser)
                crowd.set()
                wait_until(lambda: "30 of 30 services included" in models(browser)["note"], "Waiting for thirty services")
                for width in (1376, 390):
                    fits(browser, width, "many")
                viewport(browser, 1376)
                browser.click('[data-service-row]:nth-of-type(29) [data-reading="speed"]')
                emphasised = [row["name"] for row in models(browser)["rows"] if row["opacity"] == 1]
                expect(len(emphasised), 1)
                capture(browser, OUTPUT / "many-emphasised.png")
            browser.record(
                hub, OUTPUT, story=STORY, **evidence, widths=[1376, 390],
                inputs="Four paired HTTPS test reporters at one-second intervals with controlled counters: a model "
                       "split over two Sparks, an averaged engine and a slot-read one, then thirty services",
                pending="Compare with real engines on authorized Sparks and a physical phone",
            )


if __name__ == "__main__":
    main()
