import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import Iterator

from agents import report, snapshot
from chromium import Browser, dashboard
from hardware import driver_text
from history import row
from hub import Hub, installation, native_arch, wait_until
from overview import Reporter, screen, selected, viewport
from web import Client

STORY = "STORY:HOST-02"
OUTPUT = Path(".artifacts/HOST-02")
UPDATE = 5
STAGES = {
    "Listed": (("580.178.04", "shared", "supported"), ("580.196.11", "shared", "supported")),
    "Unlisted": (("580.205.01", "none", "unverified"), ("580.205.01", "shared", "unverified")),
    "Rejected": (("580.205.01", "none", "unverified"), ("580.205.01", "nvml", "unverified")),
    "Unsupported": (("595.84", "nvml", "unsupported"), ("595.84", "nvml", "unsupported")),
    "Older agent": (None, None),
}
DIRECT = "read directly from the driver"
LIBRARY = "read through NVIDIA's management library"
EXPECTED = {
    "Listed": (f"Driver 580.178.04 · {DIRECT}", f"Driver 580.196.11 · {DIRECT}"),
    "Unlisted": ("Driver 580.205.01 · not yet verified · GPU activity and power not available",
                 f"Driver 580.205.01 · not yet verified · {DIRECT}"),
    "Rejected": ("Driver 580.205.01 · not yet verified · GPU activity and power not available",
                 f"Driver 580.205.01 · not yet verified · {LIBRARY}"),
    "Unsupported": (f"Driver 595.84 · unsupported driver · {LIBRARY}",) * 2,
    "Older agent": ("", ""),
}


def stream(hub: Hub, reporters: dict[str, Reporter], stop: Event, ready: Event) -> None:
    started = time.monotonic()
    tick = 0
    while not stop.is_set():
        tick += 1
        for name, node in reporters.items():
            measurements = {"memory_total": 128 << 30, "memory_available": 80 << 30, "gpu_celsius": 51}
            reading = STAGES[name][tick >= UPDATE]
            if reading is None or reading[1] != "none":
                measurements.update(gpu_pct=40, gpu_watts=38.5)
            sample = report(node.generation, tick, timestamp=int(time.time()), measurements=measurements)
            if reading:
                sample["driver"] = dict(zip(("version", "source", "support"), reading))
            node.credential.send(hub, sample).expect(204)
        if tick > UPDATE:
            ready.set()
        stop.wait(max(0, started + tick - time.monotonic()))


@contextmanager
def reporting(admin: Client, reporters: dict[str, Reporter]) -> Iterator[None]:
    ready, stop = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(stream, admin.hub, reporters, stop, ready)
        try:
            wait_until(lambda: ready.is_set() or running.done(), "Recording a driver update")
            if running.done():
                running.result()
            yield
        finally:
            stop.set()
            running.result()


def verify(browser: Browser, name: str, identity: str, stage: int) -> str:
    text = driver_text(browser, identity)
    if text != EXPECTED[name][stage]:
        raise AssertionError(f"{name} expected {EXPECTED[name][stage]!r}, saw {text!r}")
    return text


def inspect(browser: Browser, admin: Client, identities: dict[str, str]) -> dict:
    data = snapshot(admin)
    point, = [item for item in row(data, "Listed")["points"] if item["observation"]["tick"] == UPDATE - 2]
    key = f'{data["boot"]}.{point["slot"]}'
    seen = {}
    for width, label in ((1376, "desktop"), (390, "phone")):
        viewport(browser, width)
        browser.visit()
        wait_until(lambda: screen(browser)["time"].startswith("Live"), "Waiting for the live overview")
        seen["live"] = {name: verify(browser, name, identity, 1) for name, identity in identities.items()}
        browser.screenshot(OUTPUT / f"{label}-live.png")
        browser.visit("/?at=" + key)
        selected(browser, key, width)
        seen["selected"] = {name: verify(browser, name, identity, 0) for name, identity in identities.items()}
        for name, identity in identities.items():
            browser.visit(f"/sparks/{identity}?at={key}")
            selected(browser, key, width, identity)
            verify(browser, name, identity, 0)
            browser.click("#back-live")
            wait_until(lambda: screen(browser)["time"].startswith("Live"), "Waiting for live details")
            verify(browser, name, identity, 1)
            if name == "Rejected":
                browser.screenshot(OUTPUT / f"{label}-detail.png")
    return seen


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser:
            admin = Client(hub)
            admin.sign_in()
            browser.sign_in(hub)
            reporters = {name: Reporter.register(admin, name) for name in STAGES}
            identities = {name: node.credential.id for name, node in reporters.items()}
            with reporting(admin, reporters):
                seen = inspect(browser, admin, identities)
            browser.record(
                hub, OUTPUT, story=STORY, **seen, widths=[1376, 390],
                inputs="Five paired HTTPS test reporters at one-second intervals with controlled driver evidence. "
                       "One reporter omits the driver like an older agent.",
                pending="Driver selection on a physical DGX Spark. The fixture suite covers selection because "
                        "production images disable the hardware fixture.",
            )


if __name__ == "__main__":
    main()
