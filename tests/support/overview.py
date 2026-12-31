import base64
from dataclasses import dataclass
from pathlib import Path

from agents import Credential, issue_code, pair
from chromium import Browser
from history import connection
from hub import wait_until
from web import Client

LEFT = "\ue012"
END = "\ue010"


@dataclass(frozen=True)
class Reporter:
    credential: Credential
    generation: str

    @classmethod
    def register(cls, admin: Client, name: str) -> "Reporter":
        credential = pair(admin.hub, issue_code(admin, name))
        return cls(credential, credential.session(admin.hub))


def service(tokens: int, waiting: int, *, generation: str = "run-1", cache: float = 0.375,
            **counters: object) -> dict:
    return {
        "endpoint": "127.0.0.1:8000", "generation": generation, "available": True,
        "names": ["Atlas-32B", "Atlas-chat"],
        "engines": [{"scope": "0", "tokens": tokens, "waiting": waiting, "cache": cache, **counters}],
    }


def viewport(browser: Browser, width: int) -> None:
    mobile = width <= 390
    browser.command("/goog/cdp/execute", {
        "cmd": "Emulation.setDeviceMetricsOverride",
        "params": {"width": width, "height": 844 if mobile else 900, "deviceScaleFactor": 1, "mobile": mobile},
    })
    browser.command("/goog/cdp/execute", {
        "cmd": "Emulation.setTouchEmulationEnabled", "params": {"enabled": mobile},
    })


def screen(browser: Browser) -> dict:
    return browser.script("""
        const text = node => node?.getClientRects().length ? node.innerText.trim() : ""
        const dial = document.querySelector("#timeline")
        return {
            width: innerWidth, content: document.documentElement.scrollWidth,
            path: location.pathname + location.search, time: text(document.querySelector("#view-time")),
            slot: dial?.valueAsNumber, latest: Number(dial?.max), oldest: Number(dial?.min),
            coverage: text(document.querySelector("#coverage")),
            metrics: Object.fromEntries([...document.querySelectorAll("[data-cluster]")]
                .map(item => [item.dataset.cluster, text(item)])),
            cards: Object.fromEntries([...document.querySelectorAll("article[data-agent]")].map(card =>
                [card.dataset.agent, {
                    text: text(card), memory: text(card.querySelector("[data-memory]")),
                    stalls: text(card.querySelector('[data-hardware-field="memory_stall_pct"]'))
                }]))
        }
    """)


def models(browser: Browser) -> dict:
    return browser.script("""
        const text = node => node?.getClientRects().length ? node.innerText.replace(/\\s+/g, " ").trim() : ""
        const lines = new Map([...document.querySelectorAll("[data-line]")].map(line => [line.dataset.line, line]))
        const rows = [...document.querySelectorAll("[data-service-row]")].map(row => {
            const line = lines.get(row.dataset.serviceRow)
            const path = line.querySelector(".service-line")
            const style = getComputedStyle(path)
            return {
                name: text(row.querySelector(".service-name")), engine: text(row.querySelector(".service-engine")),
                note: text(row.querySelector(".service-note")),
                sparks: [...row.querySelectorAll("[data-reading=sparks] a")].map(link => [text(link), link.getAttribute("href")]),
                ...Object.fromEntries(["speed", "running", "waiting", "first_token", "cache"].map(key =>
                    [key, text(row.querySelector('[data-reading="' + key + '"]'))])),
                path: path.getAttribute("d"), average: line.querySelector(".average-band").getAttribute("d"),
                stroke: [style.stroke, style.strokeDasharray], opacity: Number(getComputedStyle(line).opacity)
            }
        })
        return {rows, note: text(document.querySelector("#coverage")), lines: lines.size,
            figures: Object.fromEntries([...document.querySelectorAll("[data-cluster]")]
                .map(item => [item.dataset.cluster, text(item)])),
            content: document.documentElement.scrollWidth}
    """)


def press(browser: Browser, keys: str) -> None:
    browser.command(browser.element("#timeline") + "/value", {"text": keys})


def selected(browser: Browser, key: str, width: int, agent: str = "") -> dict:
    path = ("/sparks/" + agent if agent else "/") + "?at=" + key
    slot = int(key.rsplit(".", 1)[1])
    state = {}

    def ready() -> bool:
        state.update(screen(browser))
        return state["time"].startswith("Selected") and state["slot"] == slot

    wait_until(ready, "Waiting for the selected second")
    if state["path"] != path:
        raise AssertionError("Navigation did not preserve the Hub identity and selected slot")
    if state["width"] != width or state["content"] > width:
        raise AssertionError(f'Expected {width}px layout, got {state["width"]}px with {state["content"]}px content')
    return state


def capture(browser: Browser, path: Path) -> None:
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
    path.write_bytes(png)


def disconnected(browser: Browser) -> str:
    connection(browser, True)
    wait_until(lambda: browser.visible("Hub disconnected") and browser.visible("Last update"),
               "Waiting for a browser warning with the last update")
    state = screen(browser)
    if "disconnected" not in state["time"] or "Live" in state["time"] or browser.visible("Offline"):
        raise AssertionError("Lost browser access must not appear live or mark the Sparks offline")
    return state["time"]
