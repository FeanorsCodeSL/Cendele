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


@dataclass(frozen=True)
class RetentionWindow:
    boot: str
    first_slot: int

    def remaining(self, now: int, *, expired: bool) -> int:
        if now < self.first_slot:
            raise AssertionError("The Hub clock moved behind the initial report")
        target = self.first_slot + (900 if expired else 885)
        return max(0, target - now)

    def check(self, view: dict, *, expired: bool) -> None:
        now = view["now"]
        oldest = max(0, now - 899)
        readings = view["readings"]
        if view["boot"] != self.boot or view["oldest"] != oldest or not view["chart"] or not readings:
            raise AssertionError(f"Lost the shared chart or its 900-slot time axis at slot {now}")
        if len(readings) > 900 or any(not oldest <= point[0] <= now for point in readings):
            raise AssertionError(f"Readings outside the retained window at slot {now}")
        if self.remaining(now, expired=expired) or (oldest > self.first_slot) != expired:
            raise AssertionError(f"Wrong side of expiry for initial slot {self.first_slot} at {now}")
        if not expired and readings[0][0] != self.first_slot:
            raise AssertionError("The initial reading expired before the retention boundary")


def reports_ready(browser: Browser, now: int, sent: dict[int, list[Reporter]]) -> bool:
    observed = browser.script("""
        const [now, slots] = arguments
        const state = window.cendele
        if (!state?.connected || state.snapshot?.now !== now || !state.history) return null
        return slots.map(slot => Object.fromEntries(state.snapshot.agents.flatMap(({id}) => {
            const report = state.history.point(id, slot)?.observation
            return report ? [[id, [report.generation, report.sequence]]] : []
        })))
    """, now, list(sent))
    return observed == [{node.credential.id: [node.generation, slot] for node in reporters}
                        for slot, reporters in sent.items()]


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
