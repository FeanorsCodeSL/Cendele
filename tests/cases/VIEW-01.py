import json
import re
import time
import unittest

from agents import report
from history import HistoryCase, connection
from hub import native_arch, wait_until
from overview import END, LEFT, Reporter, disconnected, press, reports_ready, screen, selected, service, viewport
from web import Client

STORY = "STORY:VIEW-01"
LONG_NAME = "Spark 2 " + "W" * 88
WORKER = {"local_ip": "10.1.1.2", "local_port": 51000, "remote_ip": "10.1.1.1",
          "remote_port": 29501, "worker": True}


class SharedTimeline(HistoryCase):
    with_browser = True

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.nodes = [Reporter.register(cls.admin, name) for name in ("Spark 1", LONG_NAME, "Spark 3")]
        cls.browser.sign_in(cls.hub)

    def setUp(self) -> None:
        self.sender = self.channel(Client(self.hub))
        self.viewer = self.channel(self.admin)
        self.start = self.viewer.snapshot(0)["now"] + 1000
        self.sent: dict[int, list[Reporter]] = {}
        self.first, self.second, self.third = [node.credential.id for node in self.nodes]

    def send(self, tick: int, *, group: str = "", omit: int = 0) -> None:
        for index, node in enumerate(self.nodes, 1):
            if index == omit:
                continue
            services = []
            if index == 1:
                tokens = tick * 42 if group or tick < 5 else tick * 42 - 33
                services = [service(tokens, 3, generation=group or "solo")]
            if index == 3 and group:
                services = [service(tick * 26, 1, generation="other")]
            pressure = index == 2 and tick == 5
            sample = report(node.generation, self.start + tick, services=services,
                            peers=[WORKER] if group and index == 2 else [],
                            measurements={"memory_total": 128 << 30, "memory_available": (6 if pressure else 42) << 30,
                                          "memory_stall_pct": 18.75 if pressure else 0, "gpu_pct": 88 - tick})
            sample["addresses"] = [f"10.1.1.{index}"]
            self.sender.send((self.start + tick) * 1000, node.credential, sample)
            self.sent.setdefault(self.start + tick, []).append(node)

    def at(self, tick: int) -> dict:
        return self.viewer.snapshot((self.start + tick) * 1000)

    def slowdown(self) -> str:
        for tick in range(1, 9):
            self.send(tick, omit=3 if tick == 5 else 0)
        return f'{self.at(8)["boot"]}.{self.start + 5}'

    def live_reports(self, tick: int) -> dict:
        slot = self.start + tick
        wait_until(lambda: reports_ready(self.browser, slot, self.sent), f"Waiting for reports through slot {slot}")
        state = screen(self.browser)
        self.assertEqual(state["latest"], slot)
        return state

    def open_live(self, width: int, tick: int) -> None:
        viewport(self.browser, width)
        self.browser.visit()
        state = self.live_reports(tick)
        self.assertIn("Live", state["time"])
        self.assertEqual(state["width"], width)
        self.assertLessEqual(state["content"], width)

    def point(self, kind: str) -> None:
        x, y = self.browser.script("""
            const dial = document.querySelector("#timeline")
            dial.scrollIntoView({block: "center"})
            const bounds = dial.getBoundingClientRect()
            return [Math.round(bounds.x + bounds.width/2), Math.round(bounds.y + bounds.height/2)]
        """)
        self.browser.command("/actions", {"actions": [{
            "type": "pointer", "id": kind, "parameters": {"pointerType": kind},
            "actions": [{"type": "pointerMove", "origin": "viewport", "x": x, "y": y},
                        {"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0}],
        }]})
        state = screen(self.browser)
        self.assertIn("Selected", state["time"])
        self.assertAlmostEqual(state["slot"], (state["oldest"] + state["latest"]) / 2, delta=4)

    def test_select_open_details_and_return_with_a_real_gap_at_every_width(self) -> None:
        key = self.slowdown()
        for width in (320, 390, 768, 1376):
            with self.subTest(width=width):
                self.open_live(width, 8)
                self.point("touch" if width <= 390 else "mouse")
                press(self.browser, END + LEFT * 3)
                view = selected(self.browser, key, width)
                self.assertIn(LONG_NAME, view["cards"][self.second]["text"])
                self.assertEqual(view["cards"][self.first]["memory"], "42 GiB")
                self.assertRegex(view["metrics"]["tokens_per_second"], r"^9\b")
                self.assertEqual(view["cards"][self.second]["memory"], "6 GiB")
                self.assertEqual(view["cards"][self.second]["stalls"], "18.75 %")
                self.assertIn("Gap", view["cards"][self.third]["text"])
                self.assertNotIn("42 GiB", view["cards"][self.third]["text"])
                paths = self.browser.script("""
                    const card = document.querySelector('article[data-agent="' + arguments[0] + '"]')
                    return [...card.querySelectorAll('[data-trace="gpu_pct"]')].map(path => path.getAttribute("d"))
                """, self.third)
                self.assertGreaterEqual(sum(len(re.findall("[Mm]", d)) for d in paths), 2,
                                        "The GPU line must break at the omitted slot")
                for agent in (self.second, self.third):
                    self.browser.click(f'article[data-agent="{agent}"] a[href*="/sparks/"]')
                    detail = selected(self.browser, key, width, agent)
                    self.assertEqual(detail["time"], view["time"])
                    card = detail["cards"][agent]
                    if agent == self.second:
                        self.assertEqual((card["memory"], card["stalls"]), ("6 GiB", "18.75 %"))
                    else:
                        self.assertIn("Gap", card["text"])
                        self.assertNotIn("42 GiB", card["text"])
                    self.browser.click('a[href*="/?at="]:not([aria-label])')
                    returned = selected(self.browser, key, width)
                    self.assertEqual(returned["time"], view["time"])
                    self.assertEqual(returned["cards"][self.second]["memory"], "6 GiB")
                self.browser.click("#back-live")
                latest = screen(self.browser)
                self.assertEqual(latest["path"], "/")
                self.assertIn("Live", latest["time"])
                self.assertEqual(latest["cards"][self.second]["memory"], "42 GiB")

    def test_disconnected_recovery_contact_loss_and_selection_expiry(self) -> None:
        key = self.slowdown()
        self.open_live(390, 8)
        press(self.browser, LEFT * 3)
        selected(self.browser, key, 390)
        try:
            disconnected(self.browser)
        finally:
            connection(self.browser, False)
        selected(self.browser, key, 390)
        self.send(18, omit=2)
        self.assertIn("Offline", self.live_reports(18)["cards"][self.second]["text"])
        view = selected(self.browser, key, 390)
        self.assertIn("Online", view["cards"][self.first]["text"])
        self.assertEqual(view["cards"][self.second]["memory"], "6 GiB")
        self.at(904)
        wait_until(lambda: screen(self.browser)["oldest"] == self.start + 5, "Waiting for last retained second")
        selected(self.browser, key, 390)
        self.at(905)
        wait_until(lambda: self.browser.script("""
            return document.querySelector('#selection-notice[role="status"]')?.innerText.includes("expired")
        """), "Waiting for accessible expiry notice")
        live = screen(self.browser)
        self.assertIn("Live", live["time"])
        self.assertEqual(live["path"], "/")
        self.assertNotIn("6 GiB", live["cards"][self.second]["text"])

    def test_another_hub_boot_cannot_select_the_same_slot(self) -> None:
        key = self.slowdown()
        viewport(self.browser, 768)
        other = ("0" if key[0] != "0" else "1") + key[1:]
        self.browser.visit("/?at=" + other)
        wait_until(lambda: self.browser.visible("expired"), "Waiting for a previous Hub selection to expire")
        state = screen(self.browser)
        self.assertIn("Live", state["time"])
        self.assertEqual(state["path"], "/")
        self.assertEqual(state["cards"][self.second]["memory"], "42 GiB")

    def test_confirmation_and_replacement_do_not_rewrite_historical_totals(self) -> None:
        for tick in range(1, 4):
            self.send(tick, group="alpha")
        snapshot = self.at(3)
        candidate, = [group for group in snapshot["membership"] if group["head"] == self.first]
        self.assertEqual(candidate["status"], "unresolved")
        self.assertEqual(candidate["workers"], [self.second])
        reply = self.admin.request(f'/api/v1/matches/{candidate["id"]}/confirm', {
            "csrf": self.admin.request("/matches").expect(200).csrf(), "revision": candidate["revision"],
        }).expect(200)
        self.assertEqual(json.loads(reply.text)["status"], "confirmed")
        for tick in (4, 5):
            self.send(tick, group="alpha")
        self.open_live(1376, 5)
        self.assert_totals(5, 68, 4, False)
        for tick in (6, 7):
            self.send(tick, group="beta")
        self.live_reports(7)
        self.assert_totals(7, 26, 1, True)
        for tick, rate, queue, partial in ((5, 68, 4, False), (2, 26, 1, True)):
            press(self.browser, END + LEFT * (7 - tick))
            view = selected(self.browser, f'{snapshot["boot"]}.{self.start + tick}', 1376)
            self.assert_metrics(view, rate, queue, partial)

    def test_late_revision_after_decision_replacement_preserves_historical_totals(self) -> None:
        duplicate = Reporter.register(self.admin, "Duplicate owner")
        base = (self.viewer.snapshot(0)["now"] + 1000) * 1000
        slot2 = base // 1000 + 2
        head, worker, bystander = self.nodes
        head_ip, worker_ip, bystander_ip = "10.1.9.1", "10.1.9.2", "10.1.9.3"
        head_peer = {"local_ip": head_ip, "local_port": 29501,
                     "remote_ip": worker_ip, "remote_port": 51000, "worker": False}
        worker_peer = {"local_ip": worker_ip, "local_port": 51000,
                       "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        dup_sample = report(duplicate.generation, 1, tick=1)
        dup_sample["addresses"] = [worker_ip]
        self.sender.send(base + 50, duplicate.credential, dup_sample)
        b1 = report(bystander.generation, slot2 + 10, tick=slot2 + 10,
                    services=[service(26, 1, generation="bystander")])
        b1["addresses"] = [bystander_ip]
        self.sender.send(base + 1500, bystander.credential, b1)
        for index, offset in ((1, 1500), (2, 2000)):
            hs = report(head.generation, slot2 + 10 + index, tick=slot2 + 10 + index,
                        services=[service(index * 42, 3, generation="gamma")], peers=[head_peer])
            hs["addresses"] = [head_ip]
            ws = report(worker.generation, slot2 + 10 + index, tick=slot2 + 10 + index, peers=[worker_peer])
            ws["addresses"] = [worker_ip]
            self.sender.send(base + offset, head.credential, hs)
            self.sender.send(base + offset, worker.credential, ws)
            if index == 1:
                at_slot1 = self.viewer.snapshot(base + 1500)
                proposal, = [group for group in at_slot1["membership"] if group["head"] == head.credential.id]
                self.admin.request(f'/api/v1/matches/{proposal["id"]}/confirm', {
                    "csrf": self.admin.request("/matches").expect(200).csrf(), "revision": proposal["revision"],
                }).expect(200)
        at_3060 = self.viewer.snapshot(base + 3060)
        collecting, = [group for group in at_3060["membership"] if group["head"] == head.credential.id]
        self.admin.request(f'/api/v1/matches/{collecting["id"]}/confirm', {
            "csrf": self.admin.request("/matches").expect(200).csrf(), "revision": collecting["revision"],
        }).expect(200)
        b2 = report(bystander.generation, slot2 + 11, tick=slot2 + 11,
                    services=[service(52, 1, generation="bystander")])
        b2["addresses"] = [bystander_ip]
        self.sender.send(base + 3100, bystander.credential, b2)
        after = self.viewer.snapshot(base + 3100)
        viewport(self.browser, 1376)
        self.browser.visit(f'/?at={after["boot"]}.{slot2}')
        view = selected(self.browser, f'{after["boot"]}.{slot2}', 1376)
        self.assert_metrics(view, 68, 4, False)

    def assert_totals(self, tick: int, rate: int, queue: int, partial: bool) -> None:
        self.assertEqual(self.at(tick)["inference"]["totals"],
                         {"tokens_per_second": rate, "waiting": queue, "running": None, "averaged": 0,
                          "partial": partial})
        self.assert_metrics(screen(self.browser), rate, queue, partial)

    def assert_metrics(self, view: dict, rate: int, queue: int, partial: bool) -> None:
        self.assertRegex(view["metrics"]["tokens_per_second"], rf"^{rate}\b")
        self.assertRegex(view["metrics"]["waiting"], rf"^{queue}\b")
        self.assertIn("1 of 2" if partial else "2 of 2", view["coverage"])
        self.assertEqual("excluded" in view["coverage"], partial)


class OverviewEdgeStates(HistoryCase):
    with_browser = True

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.awaiting = cls.register_node("Awaiting Spark")
        cls.offline = cls.register_node("Offline Spark")
        cls.online = cls.register_node("Online Spark")
        cls.browser.sign_in(cls.hub)

    @classmethod
    def register_node(cls, name: str) -> Reporter:
        return Reporter.register(cls.admin, name)

    def setUp(self) -> None:
        self.sender = self.channel(Client(self.hub))
        self.viewer = self.channel(self.admin)

    def test_memory_marker_alignment_port_summary_states_and_initial_disconnect(self) -> None:
        port = [{"port": "eth0", "transport": "ethernet", "rx_bps": 1048576, "tx_bps": 2097152}]
        self.sender.send(50000, self.offline.credential, report(
            self.offline.generation, 1,
            measurements={"memory_total": 64 << 30, "memory_available": 32 << 30, "gpu_pct": 10, "network": port},
        ))
        self.sender.send(50000, self.online.credential, report(
            self.online.generation, 1,
            measurements={"memory_total": 64 << 30, "memory_available": 40 << 30, "gpu_pct": 25, "network": port},
        ))
        self.sender.send(100000, self.online.credential, report(
            self.online.generation, 2, tick=51,
            measurements={"memory_total": 64 << 30, "memory_available": 48 << 30, "gpu_pct": 30, "network": port},
        ))
        self.viewer.snapshot(100000)

        viewport(self.browser, 1376)
        self.browser.visit("/")
        wait_until(lambda: self.browser.script("return window.cendele?.snapshot?.now === 100"),
                   "Waiting for short-uptime snapshot")

        def port_summaries() -> dict:
            return self.browser.script("""
                return Object.fromEntries([...document.querySelectorAll('.spark-card[data-agent]')].map(card => {
                    const summary = card.querySelector('.port-summary')
                    return [card.dataset.agent, [summary.firstElementChild.textContent, summary.lastElementChild.textContent]]
                }))
            """)

        live_ports = port_summaries()
        self.assertEqual(live_ports[self.awaiting.credential.id], ["Network", "Awaiting data"])
        self.assertEqual(live_ports[self.offline.credential.id], ["Network", "Offline"])
        self.assertEqual(live_ports[self.online.credential.id][0], "Ethernet eth0")

        for path in ("/", "/sparks/" + self.online.credential.id):
            with self.subTest(marker_page=path):
                if path != "/":
                    self.browser.visit(path)
                    wait_until(lambda: self.browser.script("return window.cendele?.snapshot?.now === 100"),
                               "Waiting for detail snapshot")
                markers = self.browser.script("""
                    window.cendele.history.select(50)
                    const card = document.querySelector('.spark-card[data-agent="' + arguments[0] + '"]')
                    return {
                        monitor: document.querySelector('#monitor .plot-window svg .marker').getAttribute('d'),
                        gpu: card.querySelector('.gpu-trend .marker')?.getAttribute('d') ?? null,
                        memory: card.querySelector('.memory-history svg .marker').getAttribute('d'),
                        line: card.querySelector('.history-line').getAttribute('d'),
                    }
                """, self.online.credential.id)
                self.assertEqual(markers["monitor"], "M450 0V160")
                if path == "/":
                    self.assertEqual(markers["gpu"], "M450 0V160")
                self.assertEqual(markers["memory"], "M849 0V96")
                self.assertIn("M849 ", markers["line"])
                if path == "/":
                    hist_ports = port_summaries()
                    self.assertEqual(hist_ports[self.offline.credential.id][0], "Ethernet eth0")
                    self.assertEqual(hist_ports[self.awaiting.credential.id], ["Network", "Gap"])
                cleared = self.browser.script("""
                    window.cendele.history.select(null)
                    return [...document.querySelectorAll('.marker')].map(node => node.getAttribute('d'))
                """)
                self.assertTrue(all(value == "" for value in cleared))

        self.viewer.snapshot(101500)
        self.browser.visit("/")
        wait_until(lambda: self.browser.script("return window.cendele?.snapshot?.now === 101"),
                   "Waiting for brief online gap")
        gap_ports = port_summaries()
        self.assertEqual(gap_ports[self.online.credential.id], ["Network", "Gap"])
        self.assertEqual(gap_ports[self.offline.credential.id], ["Network", "Offline"])
        self.assertEqual(gap_ports[self.awaiting.credential.id], ["Network", "Awaiting data"])

        self.sender.send(102000, self.online.credential, report(
            self.online.generation, 3, tick=53,
            measurements={"memory_total": 64 << 30, "memory_available": 48 << 30, "gpu_pct": 30},
        ))
        self.viewer.snapshot(102000)
        wait_until(lambda: self.browser.script("return window.cendele?.snapshot?.now === 102"),
                   "Waiting for no-network report")
        self.assertEqual(port_summaries()[self.online.credential.id], ["Network", "Unavailable"])

        for path in ("/", "/sparks/" + self.online.credential.id):
            with self.subTest(initial_disconnect=path):
                self.browser.command("/goog/cdp/execute", {"cmd": "Page.enable", "params": {}})
                hook = self.browser.command("/goog/cdp/execute", {
                    "cmd": "Page.addScriptToEvaluateOnNewDocument",
                    "params": {"source": (
                        "window.__disconnectedEvents = 0; "
                        "document.addEventListener('cendele:disconnected', () => { window.__disconnectedEvents += 1 })"
                    )},
                })["identifier"]
                connection(self.browser, True)
                try:
                    self.browser.visit(path)
                    wait_until(lambda: self.browser.script(
                        "return document.documentElement.dataset.connection === 'disconnected'"
                    ), "Waiting for initial disconnect")
                    time.sleep(1.5)
                    state = self.browser.script("""
                        const time = document.getElementById('view-time')
                        const range = document.getElementById('timeline')
                        return {
                            events: window.__disconnectedEvents,
                            time: time.textContent,
                            live: time.dataset.live,
                            valuetext: range.getAttribute('aria-valuetext'),
                            disabled: [range.disabled, document.getElementById('earlier').disabled,
                                       document.getElementById('later').disabled],
                            backHidden: document.getElementById('back-live').hidden,
                            plotState: document.getElementById('plot-state').textContent,
                            warning: document.getElementById('connection-warning').textContent,
                            statuses: [...document.querySelectorAll('.history-status')].map(el => [el.textContent, el.dataset.warning]),
                        }
                    """)
                    self.assertEqual(state["events"], 1)
                    self.assertEqual(state["time"], "Hub disconnected")
                    self.assertEqual(state["live"], "false")
                    self.assertEqual(state["valuetext"], "Hub disconnected")
                    self.assertEqual(state["disabled"], [True, True, True])
                    self.assertTrue(state["backHidden"])
                    self.assertEqual(state["plotState"], "Hub disconnected · Chart paused")
                    self.assertEqual(state["warning"], "Hub disconnected. Retrying.")
                    self.assertTrue(state["statuses"] and all(row == ["Hub disconnected", "true"] for row in state["statuses"]))
                finally:
                    connection(self.browser, False)
                    self.browser.command("/goog/cdp/execute", {
                        "cmd": "Page.removeScriptToEvaluateOnNewDocument",
                        "params": {"identifier": hook},
                    })
                wait_until(lambda: self.browser.script(
                    "return document.documentElement.dataset.connection === 'connected' && document.getElementById('view-time').textContent.startsWith('Live')"
                ), "Waiting for recovery from initial disconnect")
                connection(self.browser, True)
                try:
                    wait_until(lambda: self.browser.script(
                        "return document.documentElement.dataset.connection === 'disconnected'"
                    ), "Waiting for subsequent disconnect")
                    time.sleep(1.5)
                    self.assertEqual(self.browser.script("return window.__disconnectedEvents"), 2)
                finally:
                    connection(self.browser, False)
                wait_until(lambda: self.browser.script(
                    "return document.documentElement.dataset.connection === 'connected'"
                ), "Waiting for recovery from subsequent disconnect")


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
