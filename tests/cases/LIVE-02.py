import unittest

from agents import report
from history import HistoryCase, connection, row
from hub import native_arch, wait_until

STORY = "STORY:LIVE-02"


class MissingReadings(HistoryCase):
    with_browser = True

    def test_silence_is_distinct_from_an_omitted_sensor_a_zero_and_a_new_pairing(self) -> None:
        self.register("New Spark")
        peer = self.register("Still online")
        generation = peer.session(self.hub)
        initial = self.viewer.snapshot(self.start)
        self.assertEqual(self.agent_row(initial)["status"], "awaiting")
        self.assertIsNone(self.agent_row(initial)["age_ms"])
        self.assertEqual(row(initial, "New Spark")["points"], [])
        self.observe(1, 0, measurements={"memory_available": 0, "gpu_pct": 0})
        zero = self.at(0)
        self.assertEqual(zero["latest"]["measurements"]["memory_available"], 0)
        self.assertEqual(zero["freshness"]["gpu_pct"], 0)
        self.assertEqual(zero["memory_status"], "fresh")
        self.assertNotIn("gpu_watts", zero["freshness"])

        for second in range(1, 11):
            self.observe(second + 1, second * 1000, measurements={"gpu_pct": 25})
            current = self.at(second * 1000)
            self.assertEqual(current["status"], "online")
            self.assertEqual(current["age_ms"], 0)
            self.assertEqual(current["freshness"]["memory_available"], second * 1000)
            self.assertEqual(current["freshness"]["gpu_pct"], 0)
            self.assertNotIn("memory_available", current["latest"]["measurements"])
            self.assertEqual(current["memory_status"], "missing" if second < 3 else "stale")
            if second == 2:
                self.assertEqual(self.at(2999)["memory_status"], "missing")

        self.observe(11, 19000, expected=409)
        self.assertEqual(self.at(19000)["status"], "online")
        self.assertEqual(self.at(19999)["age_ms"], 9999)
        self.sender.send(self.start + 20000, peer, report(generation, 1))
        stopped = self.viewer.snapshot(self.start + 20000)
        offline = self.agent_row(stopped)
        self.assertEqual(offline["status"], "offline")
        self.assertEqual(offline["age_ms"], 10000)
        self.assertIsNone(offline["latest"])
        self.assertEqual(row(stopped, "Still online")["status"], "online")
        self.assertEqual(row(stopped, "New Spark")["status"], "awaiting")
        self.assertIn("Offline", self.admin.request("/sparks/" + self.agent.id).expect(200).text)

        self.observe(12, 21000, tick=22, measurements={"gpu_pct": 30})
        resumed = self.at(21000)
        self.assertEqual(resumed["status"], "online")
        self.assertEqual(resumed["memory_status"], "stale")
        self.assertEqual(resumed["freshness"]["gpu_pct"], 0)
        self.observe(13, 22000, tick=23, measurements={"memory_available": 0})
        recovered = self.at(22000)
        self.assertEqual(recovered["memory_status"], "fresh")
        self.assertEqual(recovered["freshness"]["gpu_pct"], 1000)
        self.assertEqual([point["slot"] - self.start // 1000 for point in recovered["points"]],
                         [*range(11), 21, 22])
        self.assertNotIn("memory_available", recovered["points"][1]["observation"]["measurements"])

        self.check_browser_recovery()
        empty = self.viewer.snapshot(self.start + 922000)
        self.assertFalse(empty["more"])
        expired = self.agent_row(empty)
        self.assertEqual(expired["status"], "offline")
        self.assertEqual(expired["points"], [])
        self.assertEqual(expired["freshness"], {})
        self.assertEqual(expired["memory_status"], "unavailable")
        self.observe(13, 922000, tick=23, expected=409)
        self.assertIsNone(self.at(922000)["latest"])
        self.observe(14, 923000, tick=924)
        self.assertEqual(self.at(923000)["latest"]["sequence"], 14)

    def check_browser_recovery(self) -> None:
        self.browser.sign_in(self.hub)
        self.browser.visit("/sparks/" + self.agent.id)
        wait_until(lambda: self.browser.visible("Online") and self.browser.visible("0 GiB"),
                   "Waiting for the recovered reading")
        self.browser.script("window.cendele.history.select(arguments[0])", self.start // 1000 + 15)
        self.assertTrue(self.browser.visible("Gap"))
        self.browser.script("window.cendele.history.select(null)")
        self.assertTrue(self.browser.visible("0 GiB"))
        connection(self.browser, True)
        try:
            wait_until(lambda: self.browser.visible("Hub disconnected") and self.browser.visible("Last update"),
                       "Waiting for the browser to report a disconnected Hub")
            self.assertFalse(self.browser.visible("Offline"))
            self.assertEqual(self.at(22000)["status"], "online")
        finally:
            connection(self.browser, False)
        wait_until(lambda: self.browser.visible("Online") and not self.browser.visible("Hub disconnected"),
                   "Waiting for the browser to reconnect")
        self.assertTrue(self.browser.visible("0 GiB"))


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
