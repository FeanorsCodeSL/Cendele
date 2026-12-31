import unittest

from agents import report, snapshot
from hardware import agent_memory_text, monitor, observe, resident_bytes
from history import HistoryCase, row
from hub import installation, native_arch, wait_until
from overview import screen, selected, viewport
from web import Client

STORY = "STORY:HOST-03"
MIB = 1 << 20
NOTE = ("Cendelë memory is what the monitoring agent on this Spark uses, "
        "including system libraries it shares with other programs.")


class AgentReading(unittest.TestCase):
    def test_every_report_carries_the_resident_memory_of_the_agent_process(self) -> None:
        with installation(native_arch()) as hub:
            hub.init()
            hub.start()
            self.addCleanup(hub.stop)
            admin = Client(hub)
            admin.sign_in()
            with monitor(admin, "Real agent") as agent:
                before = resident_bytes(agent)
                measured = observe(admin, "Real agent", 3)["latest"]["measurements"]["agent_memory"]
                after = resident_bytes(agent)
                self.assertGreaterEqual(measured, min(before, after) - MIB)
                self.assertLessEqual(measured, max(before, after) + MIB)
                for point in row(snapshot(admin), "Real agent")["points"]:
                    self.assertGreater(point["observation"]["measurements"]["agent_memory"], 0)


class AgentMemoryDisplay(HistoryCase):
    with_browser = True

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.browser.sign_in(cls.hub)

    def expect(self, identity: str, text: str) -> None:
        self.assertEqual(agent_memory_text(self.browser, identity), "Cendelë memory " + text)

    def test_live_and_selected_seconds_show_it_and_an_older_agent_reads_unavailable(self) -> None:
        older = self.register("Older agent")
        generation = older.session(self.hub)
        first = self.start // 1000
        live = ((13 * MIB // 2, "6.5 MiB"), (7 * MIB, "7 MiB"), (None, "Gap"), (None, "Gap"), (None, "Stale · 3 s"))
        for second, (size, text) in enumerate(live):
            measurements = {"gpu_pct": 40, **({"agent_memory": size} if size else {})}
            self.observe(second + 1, second * 1000, measurements=measurements)
            self.sender.send(self.start + second * 1000, older,
                             report(generation, second + 1, measurements={"gpu_pct": 40}))
            for path in ("/", "/sparks/" + self.agent.id):
                self.browser.visit(path)
                wait_until(lambda: screen(self.browser)["latest"] == first + second, "Waiting for the live second")
                self.expect(self.agent.id, text)
            self.browser.visit("/")
            wait_until(lambda: screen(self.browser)["latest"] == first + second, "Waiting for the live second")
            self.expect(older.id, "Unavailable")
        self.browser.visit("/sparks/" + older.id)
        wait_until(lambda: screen(self.browser)["latest"] == first + 4, "Waiting for the older agent")
        self.expect(older.id, "Unavailable")
        self.assertTrue(self.browser.visible(NOTE))
        self.observe(6, 6000, tick=7, measurements={"agent_memory": 6 * MIB})
        boot = self.viewer.snapshot(self.start + 6000)["boot"]
        past = {0: "6.5 MiB", 1: "7 MiB", 2: "Unavailable", 5: "Gap", 6: "6 MiB"}
        for width in (320, 390, 1376):
            viewport(self.browser, width)
            for second, text in past.items():
                key = f"{boot}.{first + second}"
                for agent, path in (("", "/"), (self.agent.id, "/sparks/" + self.agent.id)):
                    with self.subTest(width=width, path=path, second=second):
                        self.browser.visit(f"{path}?at={key}")
                        selected(self.browser, key, width, agent)
                        self.expect(self.agent.id, text)
                        if not agent:
                            self.assertFalse(self.browser.visible(NOTE))
                            self.expect(older.id, "Unavailable" if second < 5 else "Gap")


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
