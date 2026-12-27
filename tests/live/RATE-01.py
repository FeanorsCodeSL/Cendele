from pathlib import Path

from agents import issue_code, native_agent
from chromium import Browser, dashboard
from hub import docker, installation, native_arch, wait_until
from performance import counter_stream
from web import Client

STORY = "STORY:RATE-01"
OUTPUT = Path(".artifacts/RATE-01")


def read(browser: Browser) -> dict:
    return browser.script("""
        const panel = document.querySelector("[data-inference]")
        const engine = panel?.querySelector('[data-engine="0"]')
        const sample = window.cendele?.snapshot?.agents[0]?.latest
        if (!engine || !sample || !engine.getClientRects().length) return {}
        const get = key => engine.querySelector("[data-" + key + "]")?.innerText.trim()
        const source = sample.services[0]?.engines[0]
        if (!source) return {}
        return {sequence: sample.sequence, counter: source.tokens, count: source.first_count,
                aliases: sample.services[0].names, service_count: panel.querySelectorAll("[data-inference-service]").length,
                rate: get("rate"), waiting: get("waiting"), cache: get("cache"),
                latency: get("p95"), observations: get("first-count")}
    """)


def capture(browser: Browser, name: str, expected: dict, timeout: int = 15) -> dict:
    view = {}

    def visible() -> bool:
        view.clear()
        view.update(read(browser))
        return all(view.get(key) == value for key, value in expected.items())

    try:
        wait_until(visible, "Waiting for " + name, timeout=timeout)
    except TimeoutError as error:
        browser.screenshot(OUTPUT / "unexpected.png")
        raise AssertionError(f"Expected {expected} for {name}, saw {view}") from error
    browser.script('document.querySelector("[data-inference]").scrollIntoView({block:"center"})')
    browser.screenshot(OUTPUT / f"{name}.png")
    return view


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser, counter_stream(hub.network) as stream, native_agent(hub.network) as agent:
            admin = Client(hub)
            admin.sign_in()
            agent.pair(issue_code(admin, "Mithril"), hub.issuer_digest())
            agent.start()
            browser.sign_in(hub)
            fast = capture(browser, "fast", {
                "rate": "42 tokens/s", "cache": "37.5%", "waiting": "3 waiting",
                "aliases": ["Acorn", "Acorn-chat"], "service_count": 1,
            })
            slow = capture(browser, "slowdown", {"rate": "10 tokens/s"})
            nineteen = capture(browser, "nineteen", {
                "count": 19, "observations": "19 first tokens", "latency": "Insufficient data",
            }, timeout=75)
            docker("exec", stream, "touch", "/tmp/slow")
            twenty = capture(browser, "twenty", {
                "count": 20, "observations": "20 first tokens", "latency": "150 ms", "rate": "10 tokens/s",
            })
            docker("exec", stream, "touch", "/tmp/reset")
            reset = capture(browser, "reset", {"counter": 0, "rate": "Unavailable"})
            measurements = docker("logs", stream).splitlines()[1:]
            counters = [list(map(int, line.split())) for line in measurements]
            for reading, step in [(fast, 42), (slow, 10), (twenty, 10)]:
                index = next(i for i, sample in enumerate(counters) if sample[1] == reading["counter"])
                if index == 0 or counters[index][1] - counters[index - 1][1] != step:
                    raise AssertionError("Displayed throughput disagrees with source counter increments")
            if not any(row[2:] == [20, 18] for row in counters):
                raise AssertionError("The source did not expose the expected latency distribution")
            browser.record(
                hub, OUTPUT, story=STORY, readings=[fast, slow, nineteen, twenty, reset], source=counters,
                inputs="Native Linux agent reading one controlled local vLLM metrics endpoint at one-second intervals",
                distribution="18 first tokens at or below 100 ms, 20 at or below 200 ms. Rank 19 interpolates to 150 ms.",
                pending="Compare against independent counters from an authorized vLLM deployment",
            )


if __name__ == "__main__":
    main()
