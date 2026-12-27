import time
from pathlib import Path

from agents import issue_code, native_agent
from chromium import Browser, dashboard
from hub import installation, native_arch, wait_until
from web import Client

STORY = "STORY:LIVE-01"
OUTPUT = Path(".artifacts/LIVE-01")
NAME = "North Spark"


def read_tab(browser: Browser, tab: str) -> dict:
    browser.command("/window", {"handle": tab})
    return browser.script("""
        const state = window.cendele
        const spark = state?.snapshot?.agents[0]
        if (!state?.history || !spark || !state.connected) return {}
        return {
            name: spark.name,
            status: spark.status,
            now: state.snapshot.now,
            oldest: state.snapshot.oldest,
            chart: !!document.querySelector(".memory-history .history-line")?.getAttribute("d"),
            readings: state.history.points(spark.id).map(point => [
                point.slot, point.receipt_ms, point.observation.timestamp, point.observation.sequence
            ])
        }
    """)


def paired_tabs(browser: Browser) -> list[str]:
    path = browser.script("return document.querySelector('.spark-card a').pathname")
    primary = browser.command("/window")
    browser.visit(path)
    other = browser.command("/window/new", {"type": "tab"})["handle"]
    browser.command("/window", {"handle": other})
    browser.visit(path)
    for tab in (primary, other):
        wait_until(lambda: read_tab(browser, tab).get("chart", False), "Waiting for a live memory chart")
    return [primary, other]


def compare_minute(first: dict, second: dict, start: int) -> list[list[int]]:
    if first["name"] != NAME or second["name"] != NAME:
        raise AssertionError("The two tabs did not open the same Spark")
    end = start + 60
    left = [sample for sample in first["readings"] if start < sample[0] <= end]
    right = [sample for sample in second["readings"] if start < sample[0] <= end]
    if left != right or len(left) != 60 or left[-1][3] - left[0][3] != 59:
        raise AssertionError("Expected 60 shared, consecutive reports with identical timestamps")
    return left


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser, native_agent(hub.network) as agent:
            admin = Client(hub)
            admin.sign_in()
            agent.pair(issue_code(admin, NAME), hub.issuer_digest())
            agent.start()
            browser.sign_in(hub)
            tabs = paired_tabs(browser)
            opening = read_tab(browser, tabs[0])
            first_slot = opening["readings"][0][0]
            start = opening["now"]
            started = time.monotonic()
            time.sleep(60)
            for tab in tabs:
                wait_until(lambda: read_tab(browser, tab).get("now", 0) >= start + 61,
                           "Waiting for both tabs to complete the same minute")
            first, second = [read_tab(browser, tab) for tab in tabs]
            shared = compare_minute(first, second, start)
            browser.screenshot(OUTPUT / "minute.png")
            time.sleep(max(0, 885 - (time.monotonic() - started)))
            near_end = read_tab(browser, tabs[1])
            if not near_end["chart"] or near_end["readings"][0][0] != first_slot:
                raise AssertionError("The initial reading expired before the retention boundary")
            browser.screenshot(OUTPUT / "before-expiry.png")
            time.sleep(max(0, 900 - (time.monotonic() - started)))
            wait_until(lambda: read_tab(browser, tabs[1]).get("oldest", 0) > first_slot,
                       "Waiting for the initial report to expire")
            elapsed = time.monotonic() - started
            after = read_tab(browser, tabs[1])
            if (not after["chart"] or after["oldest"] != after["now"] - 899
                    or after["readings"][0][0] < after["oldest"] or len(after["readings"]) > 900):
                raise AssertionError("The browser kept an expired report or lost its shared time axis")
            browser.screenshot(OUTPUT / "after-expiry.png")
            agent.stop()
            hub.restart()
            browser.visit()
            wait_until(lambda: read_tab(browser, tabs[1]).get("status") == "awaiting",
                       "Waiting for the retained Spark after the Hub restart")
            restarted = read_tab(browser, tabs[1])
            if restarted["name"] != NAME or restarted["readings"] or restarted["chart"]:
                raise AssertionError("Expected a retained name with an empty chart")
            browser.screenshot(OUTPUT / "restarted.png")
            browser.record(hub, OUTPUT, story=STORY, tabs=2, reports_in_minute=len(shared),
                           shared_slot_receipt_timestamp_sequence=shared, elapsed_seconds=elapsed,
                           initial_slot=first_slot, last_pre_expiry_slot=near_end["now"],
                           oldest_after_expiry=after["oldest"], retained_points=len(after["readings"]),
                           restart=restarted, inputs="One native agent reading Linux VM memory, real time, "
                                                    "two Chromium tabs and a disposable Hub")


if __name__ == "__main__":
    main()
