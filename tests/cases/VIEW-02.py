import re
import unittest

from agents import report
from history import HistoryCase, connection
from hub import native_arch, wait_until
from overview import Reporter, disconnected, models, reports_ready, viewport
from performance import served
from web import Client

STORY = "STORY:VIEW-02"
WIDTHS = (320, 390, 768, 1376)
HEAD = {"local_ip": "10.1.1.1", "local_port": 29501, "remote_ip": "10.1.1.2", "remote_port": 51000, "worker": False}
WORKER = {"local_ip": "10.1.1.2", "local_port": 51000, "remote_ip": "10.1.1.1", "remote_port": 29501, "worker": True}


def live(tokens: int, *, scope: str = "0", **counters: object) -> dict:
    return {"scope": scope, "tokens": tokens, "running": 2, "waiting": 3, "cache": 0.5, **counters}


def slots(tokens: int) -> dict:
    return {"scope": "0", "tokens": tokens, "running": 1}


def finished(completed: int) -> dict:
    return {"scope": "0", "completed": completed, "running": 1, "waiting": 0, "cache": 0.25}


def arrivals(count: int, slow: int = 0) -> dict:
    return {"first_count": count, "buckets": [{"upper_seconds": 0.1, "count": count - slow},
                                              {"upper_seconds": 0.5, "count": count},
                                              {"upper_seconds": None, "count": count}]}


def breaks(path: str) -> int:
    return len(re.findall("M", path)) - 1


class SeveralModels(HistoryCase):
    with_browser = True

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.nodes = [Reporter.register(cls.admin, f"Spark {index}") for index in range(1, 5)]
        cls.browser.sign_in(cls.hub)

    def setUp(self) -> None:
        self.sender = self.channel(Client(self.hub))
        self.viewer = self.channel(self.admin)
        self.start = self.viewer.snapshot(0)["now"] + 1000
        self.sent: dict[int, list[Reporter]] = {}
        self.addCleanup(viewport, self.browser, 1376)

    def send(self, tick: int, *sparks: list[dict] | None, peers: tuple[dict, ...] = (),
             stopped: dict[int, list[str]] | None = None) -> None:
        for index, (node, services) in enumerate(zip(self.nodes, sparks), 1):
            if services is None:
                continue
            links = [peer for peer in peers if peer["local_ip"] == f"10.1.1.{index}"]
            sample = report(node.generation, self.start + tick, services=services, peers=links)
            sample["addresses"] = [f"10.1.1.{index}"]
            if stopped and index in stopped:
                sample["stopped"] = stopped[index]
            self.sender.send((self.start + tick) * 1000, node.credential, sample)
            self.sent.setdefault(self.start + tick, []).append(node)

    def show(self, tick: int, *, visit: bool = True) -> dict:
        self.viewer.snapshot((self.start + tick) * 1000)
        if visit:
            self.browser.visit()
        slot = self.start + tick
        wait_until(lambda: reports_ready(self.browser, slot, self.sent), f"Waiting for reports through slot {slot}")
        return models(self.browser)

    def select(self, tick: int | None) -> dict:
        slot = None if tick is None else self.start + tick
        self.assertTrue(self.browser.script("return window.cendele.history.select(arguments[0])", slot))
        return models(self.browser)

    def rows(self, view: dict) -> dict:
        return {row["engine"].rsplit(":", 1)[1]: row for row in view["rows"]}

    def test_partial_snapshot_requires_the_right_reports_for_the_same_second(self) -> None:
        first, second, third, _ = self.nodes
        slot = self.start + 12
        self.send(12, [], None, [])
        self.show(12)
        expected = {slot: [first, second, third]}
        self.assertTrue(reports_ready(self.browser, slot, {slot: [first, third]}))
        self.assertFalse(reports_ready(self.browser, slot, expected))
        self.assertFalse(reports_ready(self.browser, slot, {slot: [first, second]}))
        self.send(12, None, [])
        self.show(12, visit=False)
        self.assertTrue(reports_ready(self.browser, slot, expected))
        self.assertFalse(reports_ready(self.browser, slot + 1, expected))
        self.assertFalse(reports_ready(self.browser, slot, {slot: [first, third]}))
        stale = Reporter(second.credential, "previous-generation")
        self.assertFalse(reports_ready(self.browser, slot, {slot: [first, stale, third]}))
        self.sender.send(slot * 1000, second.credential, report(second.generation, slot + 2))
        self.browser.visit()
        wait_until(lambda: self.browser.script("""
            return window.cendele?.history?.point(arguments[0], arguments[1])?.observation.sequence
        """, second.credential.id, slot) == slot + 2, "Waiting for the same-slot replacement")
        self.assertFalse(reports_ready(self.browser, slot, expected))

    def test_a_mix_of_engines_has_added_figures_and_a_row_and_line_per_model(self) -> None:
        for tick in range(1, 63):
            group = [served("vllm", 8000, live(42 * tick, **arrivals(tick)))]
            averaged = [served("trtllm", 8355, finished(120 * (tick // 12)))]
            self.send(tick, group, averaged, [served("llamacpp", 9931, slots(10 * tick))] if tick != 50 else None,
                      peers=(HEAD, WORKER))
        view = self.show(62)
        self.assertEqual(view["figures"], {"tokens_per_second": "52 tokens/s", "running": "4 requests",
                                           "waiting": "3 requests"})
        self.assertIn("3 of 3 services included", view["note"])
        self.assertIn("Live speed leaves out 1 service that gives only a one-minute average", view["note"])
        self.assertNotIn("Partial", view["note"])
        rows = self.rows(view)
        group, averaged, slot_read = rows["8000"], rows["8355"], rows["9931"]
        self.assertEqual((group["name"], group["engine"]), ("Acorn-vllm", "vLLM · 127.0.0.1:8000"))
        self.assertEqual([name for name, _ in group["sparks"]], ["Spark 1", "Spark 2"])
        self.assertEqual([name for name, _ in averaged["sparks"]], ["Spark 2"])
        self.assertEqual([group[key] for key in ("speed", "running", "waiting", "first_token", "cache")],
                         ["42 tokens/s", "2", "3", "95 ms", "50 %"])
        self.assertEqual(averaged["speed"], "10 tokens/s One-minute average, not live")
        self.assertEqual(averaged["waiting"], "0")
        self.assertEqual([slot_read[key] for key in ("speed", "waiting", "first_token", "cache")],
                         ["10 tokens/s", "Not reported", "Not reported", "Not reported"])
        self.assertEqual(averaged["average"], averaged["path"])
        self.assertTrue(averaged["path"])
        self.assertEqual((group["average"], slot_read["average"]), ("", ""))
        self.assertEqual([breaks(row["path"]) for row in (group, averaged, slot_read)], [0, 0, 1])
        self.assertEqual(len({row["stroke"][0] for row in view["rows"]}), 3)
        self.assertEqual(len({row["stroke"][1] for row in view["rows"]}), 3)

        for width in WIDTHS:
            with self.subTest(width=width):
                viewport(self.browser, width)
                selected = self.select(50)
                self.assertLessEqual(selected["content"], width)
                rows = self.rows(selected)
                self.assertEqual(rows["8000"]["speed"], "42 tokens/s")
                self.assertEqual(rows["8355"]["speed"], "Insufficient data Average needs one full minute")
                self.assertEqual({rows["9931"][key] for key in ("speed", "running", "cache")}, {"Gap"})
                self.assertIn("Partial totals: 1 service cannot be read because the Spark is not reporting", selected["note"])
                query = self.browser.script("return location.search")
                self.assertTrue(query.endswith(f".{self.start + 50}"))
                for row in selected["rows"]:
                    self.assertTrue(all(link.endswith(query) for _, link in row["sparks"]))
                returned = self.select(None)
                self.assertEqual(self.rows(returned)["9931"]["speed"], "10 tokens/s")
                self.assertLessEqual(returned["content"], width)

    def test_several_engine_scopes_add_speed_and_show_the_worst_cache_and_first_token(self) -> None:
        for tick in range(1, 64):
            second = live(20 * tick, scope="1", cache=0.875, **arrivals(tick, slow=tick))
            if tick == 63:
                second = {"scope": "1", "running": 0, "waiting": 0}
            self.send(tick, [served("sglang", 30000, live(22 * tick, **arrivals(tick)), second)],
                      [served("vllm", 8000, live(5, running=0, waiting=0, cache=0, **arrivals(tick // 10)))],
                      [served("vllm", 8100, {"scope": "0", "running": 1})])
        view = self.show(63)
        rows = self.rows(view)
        self.assertEqual([rows["8000"][key] for key in ("speed", "running", "waiting", "first_token", "cache")],
                         ["0 tokens/s", "0", "0", "Insufficient data 6 of 20 first tokens", "0 %"])
        self.assertEqual([rows["8100"][key] for key in ("speed", "waiting", "cache")], ["Unavailable"] * 3)
        partial = rows["30000"]
        self.assertEqual([partial[key] for key in ("speed", "first_token", "cache")],
                         ["22 tokens/s 1 of 2 engines", "95 ms Highest of 1 of 2", "50 % Highest of 1 of 2"])
        self.assertIn("Partial totals: some readings are missing", view["note"])
        whole = self.rows(self.select(62))["30000"]
        self.assertEqual([whole[key] for key in ("speed", "running", "waiting", "first_token", "cache")],
                         ["42 tokens/s", "4", "6", "480 ms Highest of 2", "87.5 % Highest of 2"])

    def test_an_excluded_model_stays_visible_and_says_why(self) -> None:
        for tick in range(1, 5):
            self.send(tick, [served("vllm", 8000, live(42 * tick))], [], [served("llamacpp", 9931, slots(10 * tick))],
                      peers=(WORKER,))
        view = self.show(4)
        row = self.rows(view)["8000"]
        self.assertIn("Excluded from totals. Both Sparks have not verified the same link.", row["note"])
        self.assertIn("Review match", row["note"])
        self.assertEqual([name for name, _ in row["sparks"]], ["Spark 1", "Spark 2"])
        self.assertEqual(row["speed"], "42 tokens/s")
        self.assertTrue(row["path"])
        self.assertEqual(view["figures"]["tokens_per_second"], "10 tokens/s")
        self.assertIn("1 of 2 services included · 1 excluded", view["note"])
        self.assertIn("Partial totals: excluded services are not added", view["note"])
        self.send(5, [{**served("vllm", 8000), "available": False}], [])
        silent = self.show(5, visit=False)
        self.assertIn("The service is not answering", self.rows(silent)["8000"]["note"])
        self.assertEqual(silent["figures"]["tokens_per_second"], "Unavailable")
        self.assertIn("No figure can be added up", silent["note"])

    def test_an_address_without_a_known_engine_is_never_called_vllm(self) -> None:
        refused = {**served("vllm", 8300), "available": False, "names": [], "engines": [], "limited": "denied"}
        del refused["kind"]
        sleeping = {**served("llamacpp", 9931), "engines": [], "limited": "sleep-enabled"}
        self.send(1, [refused, sleeping], [])
        view = self.show(1)
        rows = self.rows(view)
        self.assertEqual(rows["8300"]["engine"], "Unknown engine · 127.0.0.1:8300")
        self.assertIn("This address answers without saying which engine it runs", rows["8300"]["note"])
        self.assertNotIn("not answering", rows["8300"]["note"])
        self.assertEqual(rows["9931"]["engine"], "llama.cpp · 127.0.0.1:9931")
        self.assertIn("Open its Spark to see why", rows["9931"]["note"])
        self.assertNotIn("vLLM", self.browser.script("return document.querySelector('main').innerText"))

    def test_a_link_to_a_past_second_opens_without_a_script_error(self) -> None:
        for tick in range(1, 4):
            self.send(tick, [])
        self.show(3)
        boot = self.browser.script("return window.cendele.snapshot.boot")
        script = self.browser.command("/goog/cdp/execute", {
            "cmd": "Page.addScriptToEvaluateOnNewDocument",
            "params": {"source": "window.failures = []; addEventListener('error', event => failures.push(event.message))"},
        })
        self.addCleanup(self.browser.command, "/goog/cdp/execute", {
            "cmd": "Page.removeScriptToEvaluateOnNewDocument", "params": script})
        self.browser.visit(f"/?at={boot}.{self.start + 2}")
        wait_until(lambda: self.browser.script("return window.cendele?.history?.selected") == self.start + 2,
                   "Waiting for the linked second")
        self.assertEqual(self.browser.script("return window.failures"), [])

    def test_a_model_that_stops_or_changes_keeps_its_own_line(self) -> None:
        def second(tick: int) -> list[dict]:
            if tick <= 6:
                return [served("vllm", 8100, live(20 * tick))]
            if tick <= 9:
                return []
            name = "Acorn-vllm" if tick <= 12 else "Birch"
            return [{**served("vllm", 8100, live(30 * tick), generation=name), "names": [name]}]

        for tick in range(1, 9):
            self.send(tick, [served("vllm", 8000, live(42 * tick))], second(tick))
        stopped = self.rows(self.show(8))
        self.assertEqual((stopped["8100"]["speed"], stopped["8100"]["note"]), ("—", "Not running at this moment."))
        self.assertTrue(stopped["8100"]["path"])
        for tick in range(9, 13):
            self.send(tick, [served("vllm", 8000, live(42 * tick))], second(tick))
        restarted = self.rows(self.show(12, visit=False))["8100"]
        self.assertEqual(restarted["speed"], "30 tokens/s")
        self.assertEqual(restarted["stroke"], stopped["8100"]["stroke"])
        self.assertEqual(breaks(restarted["path"]), 1)
        for tick in range(13, 16):
            self.send(tick, [served("vllm", 8000, live(42 * tick))], second(tick))
        view = self.show(15, visit=False)
        self.assertEqual([(row["name"], row["speed"]) for row in view["rows"]],
                         [("Acorn-vllm", "42 tokens/s"), ("Acorn-vllm", "—"), ("Birch", "30 tokens/s")])
        self.assertEqual(view["lines"], 3)
        self.assertEqual(view["rows"][1]["stroke"], restarted["stroke"])
        self.assertEqual(len({tuple(row["stroke"]) for row in view["rows"]}), 3)
        past = self.select(5)
        self.assertEqual([row["speed"] for row in past["rows"]], ["42 tokens/s", "20 tokens/s", "—"])

    def test_a_stop_on_one_spark_rescales_the_chart_until_an_earlier_selection(self) -> None:
        def neighbor(tick: int) -> list[dict]:
            return [served("sglang", 8000, live(10 * tick))]

        def check_live(view: dict) -> None:
            self.assertEqual((len(view["rows"]), view["lines"]), (1, 1))
            self.assertEqual(view["rows"][0]["name"], "Acorn-sglang")
            self.assertEqual(view["rows"][0]["speed"], "10 tokens/s")
            self.assertEqual(view["figures"], {"tokens_per_second": "10 tokens/s", "running": "2 requests",
                                               "waiting": "3 requests"})
            self.assertEqual(view["note"], "1 of 1 service included.")
            peak = self.browser.script("return document.querySelector('#monitor .scale').firstElementChild.textContent")
            self.assertEqual(peak, "10")
            self.assertFalse(self.browser.visible("Spark 1 · Gap"))
            self.assertFalse(self.browser.visible("Spark 1 · No service readings"))

        for tick in (1, 2):
            self.send(tick, [served("vllm", 8000, live(200 * tick))], neighbor(tick))
        self.send(3, [{**served("vllm", 8000), "available": False, "missing_seconds": 60}], neighbor(3))
        warning = self.show(3)
        self.assertIn("The service is not answering", warning["rows"][0]["note"])
        self.assertIn("Partial totals", warning["note"])
        self.send(4, [], neighbor(4), stopped={1: ["127.0.0.1:8000"]})
        check_live(self.show(4, visit=False))
        self.send(5, [], neighbor(5))
        self.send(6, None, neighbor(6))
        check_live(self.show(6))
        self.send(16, None, neighbor(16))
        self.send(17, None, neighbor(17))
        check_live(self.show(17))
        self.assertTrue(self.browser.visible("Offline"))
        past = self.select(2)
        self.assertEqual([row["speed"] for row in past["rows"]], ["200 tokens/s", "10 tokens/s"])
        self.assertEqual((past["lines"], past["figures"]["tokens_per_second"]), (2, "210 tokens/s"))
        self.assertTrue(past["rows"][0]["path"])
        self.assertEqual(self.select(6)["lines"], 1)
        self.select(2)
        self.browser.click("#back-live")
        check_live(models(self.browser))

    def test_a_return_rejoins_only_the_same_model_after_a_stop(self) -> None:
        stop = {1: ["127.0.0.1:8000"]}
        for tick in (1, 2):
            self.send(tick, [served("vllm", 8000, live(200 * tick))])
        self.send(3, [], stopped=stop)
        for tick in (4, 5):
            self.send(tick, [served("vllm", 8000, live(20 * tick), generation="second")])
        again = self.show(5)
        self.assertEqual(again["lines"], 1)
        self.assertEqual((again["rows"][0]["speed"], breaks(again["rows"][0]["path"])), ("20 tokens/s", 1))
        self.assertEqual(self.select(3)["rows"], [])
        self.assertEqual(self.select(None)["lines"], 1)
        self.send(6, [], stopped=stop)
        for tick in (7, 8):
            self.send(tick, [{**served("vllm", 8000, live(8 * tick), generation="third"), "names": ["Birch"]}])
        for view in (self.show(8, visit=False), self.show(8)):
            self.assertEqual((len(view["rows"]), view["lines"]), (1, 1))
            row, = view["rows"]
            self.assertEqual((row["name"], row["speed"], breaks(row["path"])), ("Birch", "8 tokens/s", 0))
        self.assertEqual(self.select(6)["lines"], 0)
        previous, = self.select(5)["rows"]
        self.assertEqual((previous["name"], previous["speed"]), ("Acorn-vllm", "20 tokens/s"))
        self.assertEqual(self.select(None)["lines"], 1)

    def test_a_returning_engine_loses_its_startup_warning_when_the_model_appears(self) -> None:
        self.send(1, [served("tensorfold", 9003, live(10))])
        self.send(2, [], stopped={1: ["127.0.0.1:9003"]})
        pending = {"endpoint": "127.0.0.1:9003", "generation": "starting", "names": [],
                   "engines": [], "available": False, "missing_seconds": 1}
        self.send(3, [pending])
        self.assertEqual(self.show(3)["lines"], 1)
        for tick in (4, 5):
            self.send(tick, [{**served("tensorfold", 9003, live(8 * tick), generation="ready"), "names": ["Hazel"]}])
        for view in (self.show(5, visit=False), self.show(5)):
            self.assertEqual([row["name"] for row in view["rows"]], ["Hazel"])
            self.assertEqual(view["lines"], 1)
        self.assertEqual(self.select(3)["rows"][0]["name"], "Model name unavailable")
        self.assertEqual(self.select(None)["lines"], 1)

    def test_latest_stop_hides_only_its_endpoint_while_history_loads(self) -> None:
        for tick in (1, 2):
            self.send(tick, [served("vllm", 8000, live(200 * tick)), served("sglang", 8100, live(10 * tick))])
        self.send(3, [served("sglang", 8100, live(30))], stopped={1: ["127.0.0.1:8000"]})
        script = self.browser.command("/goog/cdp/execute", {
            "cmd": "Page.addScriptToEvaluateOnNewDocument",
            "params": {"source": """
                const request = window.fetch
                window.fetch = async (...args) => {
                    const response = await request(...args)
                    if (!String(args[0]).startsWith("/api/v1/snapshot")) return response
                    const page = await response.json()
                    for (const agent of page.agents) agent.points = agent.points.filter(point => point.slot < page.now)
                    return Response.json({...page, more: true})
                }
            """},
        })
        self.addCleanup(self.browser.command, "/goog/cdp/execute", {
            "cmd": "Page.removeScriptToEvaluateOnNewDocument", "params": script})
        self.browser.visit()
        loaded = {slot: nodes for slot, nodes in self.sent.items() if slot < self.start + 3}
        wait_until(lambda: reports_ready(self.browser, self.start + 3, loaded), "Waiting for the first history page")
        self.assertFalse(reports_ready(self.browser, self.start + 3, self.sent))
        view = models(self.browser)
        row, = view["rows"]
        self.assertEqual((row["name"], row["speed"], view["lines"]), ("Acorn-sglang", "10 tokens/s", 1))
        self.assertEqual(self.select(2)["lines"], 2)
        self.assertEqual(self.select(None)["lines"], 1)

    def test_thirty_services_stay_readable_and_a_row_emphasises_its_line(self) -> None:
        counts = (8, 8, 8, 6)
        for tick in range(1, 4):
            self.send(tick, *[[served("vllm", 8000 + 100 * port, live((10 + 10 * port + spark) * tick))
                               for port in range(count)] for spark, count in enumerate(counts)])
        view = self.show(3)
        self.assertEqual((len(view["rows"]), view["lines"]), (30, 30))
        self.assertIn("30 of 30 services included", view["note"])
        strokes = [tuple(row["stroke"]) for row in view["rows"]]
        self.assertEqual(len(set(strokes[:24])), 24)
        self.assertEqual(len(set(strokes[24:])), 1)
        self.assertFalse(set(strokes[24:]) & set(strokes[:24]))
        for width in WIDTHS:
            with self.subTest(width=width):
                viewport(self.browser, width)
                self.assertLessEqual(models(self.browser)["content"], width)
        self.browser.script("document.querySelectorAll('[data-service-row]')[27].querySelector('a').focus()")
        focused = models(self.browser)["rows"]
        self.assertEqual([index for index, row in enumerate(focused) if row["opacity"] == 1], [27])
        self.assertNotIn(tuple(focused[27]["stroke"]), strokes)
        x, y = self.browser.script("""
            const cell = document.querySelectorAll('[data-service-row]')[4].querySelector('[data-reading=speed]')
            cell.scrollIntoView({block: "center"})
            const box = cell.getBoundingClientRect()
            return [Math.round(box.x + 4), Math.round(box.y + 4)]
        """)
        self.browser.command("/actions", {"actions": [{
            "type": "pointer", "id": "mouse", "parameters": {"pointerType": "mouse"},
            "actions": [{"type": "pointerMove", "origin": "viewport", "x": x, "y": y}],
        }]})
        self.assertEqual([index for index, row in enumerate(models(self.browser)["rows"]) if row["opacity"] == 1], [4])

    def test_an_older_agent_and_a_lost_hub_still_read_correctly(self) -> None:
        def older(tick: int) -> dict:
            service = served("vllm", 8000, {"scope": "0", "tokens": 42 * tick, "waiting": 3, "cache": 0.5})
            del service["kind"]
            return service

        for tick in range(1, 4):
            self.send(tick, [older(tick)], [served("sglang", 30000, live(10 * tick))], [], [])
        for view in (self.show(3), self.select(3)):
            row = self.rows(view)["8000"]
            self.assertEqual((row["engine"], row["speed"], row["running"], row["waiting"]),
                             ("vLLM · 127.0.0.1:8000", "42 tokens/s", "Unavailable", "3"))
            self.assertEqual(view["figures"], {"tokens_per_second": "52 tokens/s", "running": "Unavailable",
                                               "waiting": "6 requests"})
            self.assertIn("because an older agent does not send them", view["note"])
            self.assertNotIn("Partial", view["note"])
        self.select(None)
        try:
            disconnected(self.browser)
            self.assertEqual(self.rows(models(self.browser))["8000"]["speed"], "42 tokens/s")
            self.assertTrue(self.browser.visible("Hub disconnected · Chart paused"))
        finally:
            connection(self.browser, False)
        wait_until(lambda: not self.browser.visible("Chart paused"), "Waiting for the chart to resume")


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
