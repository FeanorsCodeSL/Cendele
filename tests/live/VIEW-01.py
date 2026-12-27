import base64
import math
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import Iterator

from agents import report, snapshot
from chromium import Browser, dashboard
from history import connection, row
from hub import Hub, installation, native_arch, wait_until
from overview import LEFT, Reporter, disconnected, press, screen, selected, service, viewport
from web import Client

STORY = "STORY:VIEW-01"
OUTPUT = Path(".artifacts/VIEW-01")
NAMES = ("Spark 1", "Spark 2", "Spark 3")
SLOWDOWN = 72


def sensors(tick: int, index: int) -> dict:
    load = round(6 * math.sin(tick / 4 + index) + 3 * math.cos(tick / 2))
    pressure = index == 2 and 67 <= tick <= 76
    gpu = (48 if pressure else 89) + load
    return {
        "memory_total": 128 << 30, "memory_available": (6 if pressure else 28 + load) << 30,
        "memory_stall_pct": 18.75 if pressure else 0, "gpu_pct": gpu,
        "gpu_watts": 26 + gpu * 0.8, "gpu_celsius": 42 + gpu // 4, "system_celsius": 52 + load // 2,
        "network": [
            {"transport": "ethernet", "port": "en1", "rx_bps": (23 + load) << 20, "tx_bps": 4 << 20},
            {"transport": "rdma", "port": "mlx5_0:1", "rx_bps": gpu << 24,
             "tx_bps": (gpu + index) << 24, "link": "ACTIVE"},
        ],
    }


def performance(tick: int, tokens: int) -> dict:
    slow = 67 <= tick <= 76
    fast = tick - max(0, min(tick, 76) - 66)
    return service(tokens, 6 if slow else tick % 3, cache=0.875 if slow else (62 + tick % 10) / 100,
                   first_count=tick, buckets=[
                       {"upper_seconds": 0.1, "count": fast},
                       {"upper_seconds": 0.6, "count": tick},
                       {"upper_seconds": None, "count": tick},
                   ])


def stream(hub: Hub, reporters: list[Reporter], stop: Event, ready: Event) -> None:
    started = time.monotonic()
    tick = tokens = 0
    while not stop.is_set():
        tick += 1
        tokens += 9 if 67 <= tick <= 76 else round(45 + 5 * math.sin(tick / 2) + 3 * math.cos(tick * 3))
        for index, node in enumerate(reporters, 1):
            if index == 3 and 69 <= tick <= 75:
                continue
            peers = []
            if index != 3:
                peers.append({"local_ip": f"10.1.1.{index}", "local_port": 29501 if index == 1 else 51000,
                              "remote_ip": f"10.1.1.{3 - index}", "remote_port": 51000 if index == 1 else 29501,
                              "worker": index == 2})
            sample = report(node.generation, tick, timestamp=int(time.time()), measurements=sensors(tick, index),
                            services=[performance(tick, tokens)] if index == 1 else [], peers=peers)
            sample["addresses"] = [f"10.1.1.{index}"]
            node.credential.send(hub, sample).expect(204)
        if tick == 81:
            ready.set()
        remaining = started + tick - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Test reporters missed their one-second schedule")
        stop.wait(remaining)


@contextmanager
def reporting(admin: Client) -> Iterator[dict]:
    reporters = [Reporter.register(admin, name) for name in NAMES]
    before = snapshot(admin)["now"]
    wait_until(lambda: snapshot(admin)["now"] > before, "Aligning the three reporters to a new Hub second")
    ready, stop = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(stream, admin.hub, reporters, stop, ready)
        try:
            wait_until(lambda: ready.is_set() or running.done(), "Recording a full latency window and dip", timeout=95)
            if running.done():
                running.result()
            yield snapshot(admin)
        finally:
            stop.set()
            running.result()


def observe_slowdown(data: dict) -> int:
    head, worker, third = [row(data, name) for name in NAMES]
    point, = [p for p in head["points"] if p["observation"]["tick"] == SLOWDOWN]
    slot = point["slot"]
    engine, = point["inference"][0]["engines"]
    normal, = [p for p in head["points"] if p["slot"] == slot - 10]
    if normal["inference"][0]["tokens_per_second"] < 35:
        raise AssertionError("Expected normal throughput before the slowdown")
    metrics = engine["tokens_per_second"], engine["waiting"], engine["cache_pct"], engine["first_count"]
    if metrics != (9, 6, 87.5, 60):
        raise AssertionError("Unexpected slowdown counters")
    if not math.isclose(engine["p95_ms"], 350):
        raise AssertionError("Expected the six slower first tokens to raise the one-minute p95 to 350 ms")
    pressure = {p["slot"]: p["observation"]["measurements"]["memory_stall_pct"] for p in worker["points"]}
    if pressure[slot] != 18.75 or pressure[slot - 10] != 0:
        raise AssertionError("The second Spark did not record the memory stall at the slowdown")
    slots = {p["slot"] for p in third["points"]}
    if slot in slots or not min(slots) < slot < max(slots):
        raise AssertionError("The third Spark must have a gap between valid readings at the selected time")
    return slot


def capture(browser: Browser, name: str) -> None:
    browser.script("window.scrollTo({top: 0, behavior: 'instant'})")
    metrics = browser.command("/goog/cdp/execute", {"cmd": "Page.getLayoutMetrics", "params": {}})
    result = browser.command("/goog/cdp/execute", {
        "cmd": "Page.captureScreenshot",
        "params": {"format": "png", "captureBeyondViewport": True,
                   "clip": {**metrics["cssContentSize"], "scale": 1}},
    })
    png = base64.b64decode(result["data"], validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AssertionError("Expected a complete browser capture")
    (OUTPUT / f"{name}.png").write_bytes(png)


def trace(browser: Browser, data: dict) -> dict:
    slot = observe_slowdown(data)
    key = f'{data["boot"]}.{slot}'
    worker, third = [row(data, name)["id"] for name in NAMES[1:]]
    viewport(browser, 1376)
    wait_until(lambda: screen(browser)["latest"] >= slot + 6, "Waiting for recovery after the dip")
    press(browser, LEFT)
    steps = screen(browser)["slot"] - slot
    if not 0 < steps < 60:
        raise AssertionError("Slowdown not in the last minute of the timeline")
    press(browser, LEFT * steps)
    view = selected(browser, key, 1376)
    for field, value in (("tokens_per_second", "9"), ("waiting", "6"), ("cache_pct", "87.5"), ("p95_ms", "350")):
        if view["metrics"][field].split()[0] != value:
            raise AssertionError(f'Unexpected selected {field} display: {view["metrics"][field]}')
    if view["cards"][worker]["stalls"] != "18.75 %":
        raise AssertionError("The overview lost the selected memory stall on the second Spark")
    for width, label in ((1376, "desktop"), (390, "phone")):
        viewport(browser, width)
        browser.click(f'article[data-agent="{worker}"] a[href*="/sparks/"]')
        detail = selected(browser, key, width, worker)
        pressure = detail["cards"][worker]
        if (pressure["memory"], pressure["stalls"]) != ("6 GiB", "18.75 %"):
            raise AssertionError("The second Spark did not show the selected memory pressure")
        capture(browser, f"{label}-memory")
        browser.click('a[href*="/?at="]:not([aria-label])')
        returned = selected(browser, key, width)
        gap = returned["cards"][third]
        if "Gap" not in gap["text"] or "GiB" in gap["memory"]:
            raise AssertionError("The third Spark must show a gap at the selected second")
        if detail["time"] != view["time"] or returned["time"] != view["time"]:
            raise AssertionError("Navigating or resizing changed the selected time")
        capture(browser, label)
    return {"selected": view["time"], "metrics": view["metrics"], "coverage": view["coverage"],
            "spark_2": {"available": pressure["memory"], "stalls": pressure["stalls"]},
            "spark_3": "Gap", "widths": [1376, 390]}


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser:
            admin = Client(hub)
            admin.sign_in()
            browser.sign_in(hub)
            with reporting(admin) as data:
                browser.visit()
                evidence = trace(browser, data)
                browser.click("#back-live")
                try:
                    warning = disconnected(browser)
                    capture(browser, "disconnected")
                finally:
                    connection(browser, False)
                wait_until(lambda: screen(browser)["time"].startswith("Live"), "Waiting for reconnection")
                browser.record(
                    hub, OUTPUT, story=STORY, **evidence, warning=warning, reconnected=True,
                    inputs="Three paired HTTPS test reporters at one-second intervals, real Hub time, "
                           "controlled hardware, network, peer evidence and model counters. "
                           "Chromium viewport emulation and a blocked snapshot request simulate browser loss.",
                    pending="Physical Spark, real workload and physical phone comparison",
                )


if __name__ == "__main__":
    main()
