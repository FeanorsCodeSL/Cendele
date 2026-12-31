import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import Iterator

from agents import NativeAgent, report, snapshot
from chromium import Browser, dashboard
from hardware import agent_memory_text, monitor, observe, resident_bytes
from history import row
from hub import Hub, installation, native_arch, wait_until
from overview import Reporter, screen, selected, viewport
from web import Client

STORY = "STORY:HOST-03"
OUTPUT = Path(".artifacts/HOST-03")
MIB = 1 << 20
LABEL = "Cendelë memory "
CURRENT = "Current agent"
OLDER = "Older agent"


def stream(hub: Hub, reporter: Reporter, stop: Event) -> None:
    started = time.monotonic()
    tick = 0
    while not stop.is_set():
        tick += 1
        sample = report(reporter.generation, tick, timestamp=int(time.time()), measurements={
            "memory_total": 128 << 30, "memory_available": 80 << 30, "memory_stall_pct": 0,
            "gpu_pct": 40, "gpu_watts": 38.5, "gpu_celsius": 51, "system_celsius": 58,
        })
        sample["driver"] = {"version": "580.178.04", "source": "shared", "support": "supported"}
        reporter.credential.send(hub, sample).expect(204)
        stop.wait(max(0, started + tick - time.monotonic()))


@contextmanager
def older_agent(admin: Client) -> Iterator[str]:
    reporter = Reporter.register(admin, OLDER)
    stop = Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(stream, admin.hub, reporter, stop)
        try:
            yield reporter.credential.id
        finally:
            stop.set()
            running.result()


def megabytes(browser: Browser, identity: str) -> float:
    text = agent_memory_text(browser, identity)
    if not text.startswith(LABEL) or not text.endswith(" MiB"):
        raise AssertionError(f"Expected the agent's memory in MiB, saw {text!r}")
    return float(text.removeprefix(LABEL).removesuffix(" MiB"))


def compare_live(browser: Browser, agent: NativeAgent, identity: str) -> dict:
    wait_until(lambda: screen(browser)["time"].startswith("Live") and
               agent_memory_text(browser, identity).endswith(" MiB"), "Waiting for the agent's live memory")
    before = resident_bytes(agent) / MIB
    shown = megabytes(browser, identity)
    after = resident_bytes(agent) / MIB
    if not min(before, after) - 1 <= shown <= max(before, after) + 1:
        raise AssertionError(f"Process uses {before} to {after} MiB, dashboard shows {shown} MiB")
    return {"process_mib": round(after, 2), "dashboard_mib": shown}


def expect_unavailable(browser: Browser, identity: str) -> None:
    wait_until(lambda: agent_memory_text(browser, identity) == LABEL + "Unavailable",
               "Waiting for the older agent to read unavailable")


def capture(browser: Browser, identity: str, name: str) -> None:
    browser.script("""
        document.querySelector('article[data-agent="' + arguments[0] + '"] [data-hardware-field="agent_memory"]')
            .scrollIntoView({block: "center"})
    """, identity)
    browser.screenshot(OUTPUT / f"{name}.png")


def inspect(browser: Browser, admin: Client, agent: NativeAgent, current: str, older: str) -> dict:
    data = snapshot(admin)
    point = row(data, CURRENT)["points"][-3]
    recorded = point["observation"]["measurements"]["agent_memory"] / MIB
    key = f'{data["boot"]}.{point["slot"]}'
    seen = {"selected_mib": round(recorded, 2)}
    for width, label in ((1376, "desktop"), (390, "phone")):
        viewport(browser, width)
        for page, path in (("overview", "/"), ("detail", "/sparks/" + current)):
            browser.visit(path)
            seen[f"{label}_{page}"] = compare_live(browser, agent, current)
            if page == "overview":
                expect_unavailable(browser, older)
            capture(browser, current, f"{label}-{page}-live")
            browser.visit(f"{path}?at={key}")
            selected(browser, key, width, current if page == "detail" else "")
            if abs(megabytes(browser, current) - recorded) > 0.0051:
                raise AssertionError("The selected second does not show the memory recorded then")
            if page == "overview":
                expect_unavailable(browser, older)
            capture(browser, current, f"{label}-{page}-selected")
        browser.visit("/sparks/" + older)
        expect_unavailable(browser, older)
        capture(browser, older, f"{label}-detail-older")
    return seen


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser:
            admin = Client(hub)
            admin.sign_in()
            browser.sign_in(hub)
            with monitor(admin, CURRENT) as agent, older_agent(admin) as older:
                current = observe(admin, CURRENT, 5)["id"]
                observe(admin, OLDER, 5)
                seen = inspect(browser, admin, agent, current, older)
            browser.record(
                hub, OUTPUT, story=STORY, **seen, widths=[1376, 390],
                inputs="One native agent process compared with its own /proc status. One paired HTTPS test reporter "
                       "omits the reading like an older agent.",
                pending="Agent memory on a physical DGX Spark, where the driver page and system libraries differ.",
            )


if __name__ == "__main__":
    main()
