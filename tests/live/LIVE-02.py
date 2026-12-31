import time
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread
from typing import Iterator

from agents import issue_code, native_agent, pair, report
from chromium import Browser, dashboard
from history import connection
from hub import Hub, installation, native_arch, wait_until
from web import Client

STORY = "STORY:LIVE-02"
OUTPUT = Path(".artifacts/LIVE-02")


class Sensor:
    def __init__(self, hub: Hub, admin: Client):
        self.hub = hub
        self.agent = pair(hub, issue_code(admin, "Sensor test"))
        self.generation = self.agent.session(hub)
        self.omit = Event()
        self.paused = Event()
        self.finished = Event()
        self.failure = None

    def serve(self) -> None:
        started = time.monotonic()
        sequence = 0
        tick = 0
        try:
            while not self.finished.is_set():
                tick = max(tick + 1, int(time.monotonic() - started) + 1)
                if not self.paused.is_set():
                    measurements = {"memory_total": 8 << 30}
                    if not self.omit.is_set():
                        measurements["memory_available"] = 0
                    sequence += 1
                    observation = report(self.generation, sequence, tick=tick, timestamp=int(time.time()),
                                         measurements=measurements)
                    self.agent.send(self.hub, observation).expect(204)
                self.finished.wait(max(0, started + tick - time.monotonic()))
        except Exception as error:
            self.failure = error

    @contextmanager
    def running(self) -> Iterator[None]:
        thread = Thread(target=self.serve)
        thread.start()
        try:
            yield
        finally:
            self.finished.set()
            thread.join()
            if self.failure:
                raise self.failure


def observe_transitions(browser: Browser) -> None:
    browser.script("""
        function read() {
            const snapshot = window.cendele?.snapshot
            if (!snapshot || !window.cendele.history) return {}
            const spark = snapshot.agents.find(agent => agent.name === "Sensor test")
            const peer = snapshot.agents.find(agent => agent.name === "Peer")
            const card = document.querySelector('[data-agent="' + spark.id + '"]')
            const points = window.cendele.history.points(spark.id)
            return {
                status: spark.status, age_ms: spark.age_ms, sensor: spark.memory_status,
                sensor_age_ms: spark.freshness.memory_available,
                display: card.querySelector("[data-memory]").innerText,
                warning: card.querySelector(".history-status").innerText,
                peer: peer.status, peer_sequence: peer.latest?.sequence,
                slots: points.map(point => point.slot),
                missing: points.filter(point => point.observation.measurements.memory_available == null)
                               .map(point => point.slot)
            }
        }
        const changes = []
        window.sensorChanges = changes
        document.addEventListener("cendele:history", () => changes.push(read()))
        changes.push(read())
    """)


def wait_state(browser: Browser, key: str, expected: str) -> dict:
    result = {}

    def visible() -> bool:
        transition = browser.script("""
            const [key, expected] = arguments
            const changes = window.sensorChanges
            while (changes.length) {
                const state = changes.shift()
                if (state[key] === expected && state.peer === "online") return state
            }
            return null
        """, key, expected)
        if transition is None:
            return False
        result.update(transition)
        return True

    wait_until(visible, f"Waiting for {key} to reach {expected}", timeout=18)
    return result


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser, native_agent(hub.network) as peer:
            admin = Client(hub)
            admin.sign_in()
            sensor = Sensor(hub, admin)
            peer.pair(issue_code(admin, "Peer"), hub.issuer_digest())
            peer.start()
            with sensor.running():
                browser.sign_in(hub)
                observe_transitions(browser)
                initial = wait_state(browser, "display", "0 GiB")
                sensor.omit.set()
                missing = wait_state(browser, "sensor", "missing")
                if missing["display"] != "Unavailable" or not missing["missing"]:
                    raise AssertionError("A missing measurement must clear the measured zero")
                stale = wait_state(browser, "sensor", "stale")
                if not (3000 <= stale["sensor_age_ms"] < 5000 and stale["status"] == "online"
                        and "stale" in stale["warning"]):
                    raise AssertionError("Expected a sensor warning after three seconds on the reporting Spark")
                browser.screenshot(OUTPUT / "stale.png")
                sensor.paused.set()
                offline = wait_state(browser, "status", "offline")
                if not (10000 <= offline["age_ms"] < 12000 and "Offline" in offline["warning"]
                        and offline["peer_sequence"] > stale["peer_sequence"]):
                    raise AssertionError("Expected ten seconds of silence while the peer kept reporting")
                browser.screenshot(OUTPUT / "offline.png")
                sensor.omit.clear()
                sensor.paused.clear()
                recovered = wait_state(browser, "display", "0 GiB")
                last = offline["slots"][-1]
                following = [slot for slot in recovered["slots"] if slot > last]
                if not following or following[0] - last < 10 or recovered["status"] != "online":
                    raise AssertionError("Expected recovery without filling silent seconds")
                browser.screenshot(OUTPUT / "recovered.png")
                connection(browser, True)
                try:
                    wait_until(lambda: browser.visible("Hub disconnected") and browser.visible("Last update"),
                               "Waiting for a browser warning with the last update")
                    if browser.visible("Offline"):
                        raise AssertionError("Browser disconnection incorrectly marked an agent offline")
                    browser.screenshot(OUTPUT / "disconnected.png")
                finally:
                    connection(browser, False)
                wait_until(lambda: browser.script("return window.cendele.connected") and
                           not browser.visible("Hub disconnected"), "Waiting for browser reconnection")
                browser.record(hub, OUTPUT, story=STORY, zero=initial, missing=missing, stale=stale, offline=offline,
                               recovered=recovered, gap_seconds=following[0] - last - 1, reconnected=True,
                               inputs="One controlled HTTPS reporter with measured zero and sensor omission, "
                                      "one native Linux agent, real monotonic time and browser network interruption")


if __name__ == "__main__":
    main()
