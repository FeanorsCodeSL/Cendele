import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import Iterator

from agents import report
from chromium import Browser, dashboard
from hub import Hub, installation, native_arch, wait_until
from overview import Reporter, viewport
from performance import engine_cards, served
from web import Client

STORY = "STORY:RATE-02"
OUTPUT = Path(".artifacts/RATE-02")
VLLM = "127.0.0.1:8000"
LLAMA = "127.0.0.1:9931"
TRTLLM = "127.0.0.1:8355"


def stream(hub: Hub, node: Reporter, prompt: Event, stop: Event) -> None:
    started = time.monotonic()
    tick = tokens = 0
    while not stop.is_set():
        tick += 1
        tokens += 0 if prompt.is_set() else 42
        sample = report(node.generation, tick, timestamp=int(time.time()), services=[
            served("vllm", 8000, {"scope": "0", "tokens": tokens, "running": 1, "waiting": 3, "cache": 0.375}),
            served("llamacpp", 9931, {"scope": "0", "tokens": 26 * tick, "running": 2}),
            served("trtllm", 8355, {"scope": "0", "completed": 60 * (tick // 4), "running": 1, "waiting": 0,
                                    "cache": 0.25}),
        ])
        node.credential.send(hub, sample).expect(204)
        remaining = started + tick - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("The test reporter missed its one-second schedule")
        stop.wait(remaining)


@contextmanager
def reporting(hub: Hub, node: Reporter) -> Iterator[Event]:
    prompt, stop = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(stream, hub, node, prompt, stop)
        try:
            yield prompt
        finally:
            stop.set()
            running.result()


def capture(browser: Browser, name: str, expected: dict, timeout: int = 15) -> dict:
    view = {}

    def visible() -> bool:
        view.clear()
        view.update(engine_cards(browser))
        cards = view["services"]
        return all(cards.get(address, {}).get("engines", {}).get("0", {}).get(key) == value
                   for (address, key), value in expected.items())

    try:
        wait_until(visible, "Waiting for " + name, timeout=timeout)
    except TimeoutError as error:
        browser.screenshot(OUTPUT / "unexpected.png")
        raise AssertionError(f"Expected {expected} for {name}, saw {view}") from error
    browser.script('document.querySelector("[data-inference]").scrollIntoView({block: "start"})')
    browser.screenshot(OUTPUT / f"{name}.png")
    return view


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser:
            admin = Client(hub)
            admin.sign_in()
            node = Reporter.register(admin, "Mithril")
            browser.sign_in(hub)
            with reporting(hub, node) as prompt:
                warming = capture(browser, "warming", {
                    (VLLM, "rate"): "42 tokens/s", (LLAMA, "rate"): "26 tokens/s", (LLAMA, "waiting"): "Not reported",
                    (TRTLLM, "rate"): "Not reported", (TRTLLM, "average"): "Insufficient data",
                })
                averaged = capture(browser, "averaged", {(TRTLLM, "average"): "15 tokens/s"}, timeout=75)
                expected = "Total · 68 tokens/s · 4 in progress · 3 waiting · 1 averaged service left out of speed"
                if averaged["totals"] != expected:
                    raise AssertionError(f'Unexpected cluster total {averaged["totals"]}')
                viewport(browser, 390)
                phone = capture(browser, "phone", {(TRTLLM, "average"): "15 tokens/s"})
                if browser.script("return document.documentElement.scrollWidth") > 390:
                    raise AssertionError("The engine cards overflow a 390 pixel screen")
                viewport(browser, 1376)
                prompt.set()
                reading = capture(browser, "long-prompt", {
                    (VLLM, "rate"): "0 tokens/s", (VLLM, "running"): "1 in progress",
                })
            browser.record(
                hub, OUTPUT, story=STORY, readings=[warming, averaged, phone, reading],
                inputs="One paired HTTPS test reporter at one-second intervals with controlled counters for an engine "
                       "that counts live, one read by slots and one that counts finished requests",
                pending="Compare with real SGLang, llama.cpp, Ollama and TensorRT-LLM servers on an authorized Spark",
            )


if __name__ == "__main__":
    main()
