import unittest

from agents import report
from history import HistoryCase
from hub import native_arch, wait_until
from performance import engine_cards, served

STORY = "STORY:RATE-02"
VLLM = "127.0.0.1:8000"
LLAMA = "127.0.0.1:9931"
TRTLLM = "127.0.0.1:8355"
OLLAMA = "127.0.0.1:11434"
SGLANG = "127.0.0.1:30000"
TENSORFOLD = "127.0.0.1:8080"


def live(tokens: int, running: int | None = 2) -> dict:
    counts = {} if running is None else {"running": running}
    return {"scope": "0", "tokens": tokens, "waiting": 1, "cache": 0.5, **counts}


def slots(tokens: int) -> dict:
    return {"scope": "0", "tokens": tokens, "running": 1}


def finished(completed: int) -> dict:
    return {"scope": "0", "completed": completed, "running": 1, "waiting": 0, "cache": 0.25}


class UnifiedNumbers(HistoryCase):
    with_browser = True

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.browser.sign_in(cls.hub)

    def send(self, tick: int, *services: dict) -> dict:
        ms = 1000 * (tick - 1)
        self.observe(tick, ms, services=services)
        view = self.viewer.snapshot(self.start + ms)["inference"]
        rows = {row["endpoint"]: row for row in view["services"] if row["id"] == self.agent.id}
        return {"totals": view["totals"], **rows}

    def cards(self, tick: int) -> dict:
        slot = self.start // 1000 + tick - 1
        wait_until(lambda: self.browser.script("return window.cendele?.snapshot?.now === arguments[0]", slot),
                   "Waiting for the browser to show the reported second")
        return engine_cards(self.browser)

    def mixed(self, tick: int, vllm: dict) -> dict:
        return self.send(tick, served("vllm", 8000, vllm), served("llamacpp", 9931, slots(10 * tick)),
                         served("trtllm", 8355, finished(120 * (tick // 12))))

    def test_mixed_engines_share_names_units_totals_and_a_selected_second(self) -> None:
        for tick in range(1, 61):
            view = self.mixed(tick, live(42 * tick))
        self.assertIsNone(view[TRTLLM]["average_tokens_per_second"])
        self.assertTrue(view[TRTLLM]["averaged"])
        self.assertEqual(view["totals"], {"tokens_per_second": 52, "waiting": 1, "running": 4,
                                          "averaged": 1, "partial": False})
        self.browser.visit()
        warming = self.cards(60)["services"][TRTLLM]["engines"]["0"]
        self.assertEqual((warming["rate"], warming["average"]), ("Not reported", "Insufficient data"))

        view = self.mixed(61, live(42 * 61))
        self.assertEqual(view[TRTLLM]["average_tokens_per_second"], 10)
        self.assertIsNone(view[TRTLLM]["tokens_per_second"])
        self.assertFalse(view["totals"]["partial"])
        shown = self.cards(61)
        self.assertEqual(shown["totals"], "Total · 52 tokens/s · 4 in progress · 1 waiting · "
                                          "1 averaged service left out of speed")
        self.assertEqual({key: card["source"].split(" · ")[1] for key, card in shown["services"].items()},
                         {VLLM: "vLLM", LLAMA: "llama.cpp", TRTLLM: "TensorRT-LLM"})
        engines = {key: card["engines"]["0"] for key, card in shown["services"].items()}
        self.assertEqual(engines[VLLM], {
            "rate": "42 tokens/s", "average": "", "running": "2 in progress", "waiting": "1 waiting",
            "cache": "50%", "p95": "Insufficient data", "first-count": "Count unavailable"})
        self.assertEqual(engines[LLAMA], {
            "rate": "10 tokens/s", "average": "", "running": "1 in progress", "waiting": "Not reported",
            "cache": "Not reported", "p95": "Not reported", "first-count": ""})
        self.assertEqual(engines[TRTLLM], {
            "rate": "Not reported", "average": "10 tokens/s", "running": "1 in progress", "waiting": "0 waiting",
            "cache": "25%", "p95": "Insufficient data", "first-count": "Count unavailable"})

        view = self.mixed(62, live(42 * 61, running=1))
        self.assertEqual((view[VLLM]["tokens_per_second"], view[VLLM]["running"]), (0, 1))
        reading = self.cards(62)["services"][VLLM]["engines"]["0"]
        self.assertEqual((reading["rate"], reading["running"]), ("0 tokens/s", "1 in progress"))
        self.assertTrue(self.browser.script("return window.cendele.history.select(arguments[0])",
                                            self.start // 1000 + 60))
        selected = engine_cards(self.browser)
        self.assertEqual({key: card["engines"]["0"] for key, card in selected["services"].items()}, engines)
        self.assertEqual(selected["totals"], "")
        self.browser.script("window.cendele.history.select(null)")

        for tick in range(63, 66):
            view = self.mixed(tick, live(42 * tick, running=None))
        self.assertIsNone(view[VLLM]["running"])
        self.assertEqual(view["totals"]["running"], 2)
        self.assertTrue(view["totals"]["partial"])
        stale = self.cards(65)
        self.assertEqual(stale["services"][VLLM]["engines"]["0"]["running"], "Stale · 3 s")
        self.assertEqual(stale["services"][VLLM]["engines"]["0"]["rate"], "42 tokens/s")
        self.assertTrue(stale["totals"].startswith("Partial total · 52 tokens/s · 2 in progress"))

    def test_a_missing_reading_differs_from_one_the_engine_never_gives(self) -> None:
        gauge = {"scope": "0", "tokens": 100, "running": 1}
        services = [served("ollama", 11434, gauge), served("llamacpp", 9931, gauge)]
        self.send(1, *services)
        whole = self.send(2, *services)
        self.assertFalse(whole[OLLAMA]["partial"])
        self.assertFalse(whole[LLAMA]["partial"])
        self.assertFalse(whole["totals"]["partial"])
        services.append(served("sglang", 30000, gauge))
        self.send(3, *services)
        view = self.send(4, *services)
        self.assertTrue(view[SGLANG]["partial"])
        self.assertTrue(view["totals"]["partial"])
        self.browser.visit()
        services = self.cards(4)["services"]
        self.assertEqual(services[SGLANG]["engines"]["0"]["waiting"], "Unavailable")
        self.assertEqual(services[OLLAMA]["engines"]["0"]["waiting"], "Not reported")
        self.assertEqual(services[OLLAMA]["engines"]["0"]["p95"], "Not reported")
        self.assertEqual(services[OLLAMA]["engines"]["0"]["cache"], "Not reported")
        self.assertEqual(services[LLAMA]["engines"]["0"]["waiting"], "Not reported")
        empty = self.send(5, served("sglang", 30000))
        self.assertTrue(empty["totals"]["partial"])
        self.assertIsNone(empty["totals"]["tokens_per_second"])

    def test_last_stop_clears_cards_and_keeps_earlier_readings(self) -> None:
        for tick in (1, 2):
            self.send(tick, served("vllm", 8000, live(42 * tick)))
        self.browser.visit()
        self.assertIn("42 tokens/s", self.cards(2)["totals"])
        self.send(3)
        self.cards(3)
        self.assertTrue(self.browser.visible("No service readings"))
        stopped = {**report(self.generation, 4), "stopped": [VLLM]}
        self.sender.send(self.start + 3000, self.agent, stopped)
        self.assertEqual(self.cards(4), {"services": {}, "totals": ""})
        self.assertFalse(self.browser.visible("Model performance"))
        self.assertTrue(self.browser.visible("No model is running"))

        def check_stopped() -> None:
            self.assertEqual(engine_cards(self.browser), {"services": {}, "totals": ""})
            self.assertFalse(self.browser.visible("Model performance"))
            self.assertFalse(self.browser.visible(VLLM))

        for path in ("/", f"/sparks/{self.agent.id}"):
            self.browser.visit(path)
            self.cards(4)
            check_stopped()
            self.assertTrue(self.browser.script("return window.cendele.history.select(arguments[0])",
                                                self.start // 1000 + 1))
            earlier = engine_cards(self.browser)
            self.assertEqual(earlier["services"][VLLM]["engines"]["0"]["rate"], "42 tokens/s")
            self.assertEqual(earlier["totals"], "")
            if path != "/":
                self.assertTrue(self.browser.visible("Acorn-vllm"))
                self.assertEqual(self.browser.script("return document.querySelector('[data-discovery] li strong').innerText"),
                                 "Acorn-vllm")
            self.browser.click("#back-live")
            check_stopped()
        self.viewer.snapshot(self.start + 15000)
        self.cards(16)
        check_stopped()

    def test_resets_and_withheld_counts_leave_a_gap_and_recover(self) -> None:
        accumulated = [100, 118, None, 160, 175, 3, 9]
        expected = [None, 18, None, None, 15, None, 6]
        for tick, (tokens, rate) in enumerate(zip(accumulated, expected, strict=True), 1):
            counts = {} if tokens is None else {"tokens": tokens}
            engine = {"scope": "0", "running": 1, "waiting": 0, "cache": 0.5, **counts}
            view = self.send(tick, served("tensorfold", 8080, engine))
            self.assertEqual(view[TENSORFOLD]["tokens_per_second"], rate)
            self.assertEqual(view[TENSORFOLD]["partial"], rate is None)
            self.assertFalse(view[TENSORFOLD]["averaged"])
            self.assertEqual(view[TENSORFOLD]["running"], 1)

    def test_an_averaged_service_restarts_its_minute_on_a_new_run(self) -> None:
        for tick in range(1, 63):
            run = "run-1" if tick < 62 else "run-2"
            view = self.send(tick, served("ollama", 11434, finished(20 * tick), generation=run))
            if tick == 61:
                self.assertEqual(view[OLLAMA]["average_tokens_per_second"], 20)
        self.assertIsNone(view[OLLAMA]["average_tokens_per_second"])
        self.assertTrue(view[OLLAMA]["averaged"])
        self.assertEqual(view["totals"], {"tokens_per_second": None, "waiting": 0, "running": 1,
                                          "averaged": 1, "partial": False})
        self.browser.visit()
        self.assertEqual(self.cards(62)["totals"], "Total · Speed not reported · 1 in progress · 0 waiting · "
                                                   "1 averaged service left out of speed")

    def test_the_browser_names_every_engine_and_accepts_a_snapshot_without_unified_fields(self) -> None:
        for tick in (1, 2):
            self.send(tick, served("vllm", 8000, live(42 * tick)))
        self.browser.visit()
        self.cards(2)
        kinds = ["vllm", "sglang", "tensorfold", "llamacpp", "ollama", "trtllm", "nim-vllm", "nim-sglang", None]
        fields = ["tokens_per_second", "average_tokens_per_second", "running", "waiting", "cache_pct",
                  "first_count", "p95_ms"]
        labels, missing, averaged = self.browser.script("""
            const [kinds, fields] = arguments
            const {engineLabel, reported} = window.cendele
            return [kinds.map(engineLabel), kinds.map(kind => fields.filter(field => !reported(kind, field))),
                    fields.filter(field => !reported("ollama", field, true))]
        """, kinds, fields)
        self.assertEqual(labels, ["vLLM", "SGLang", "TensorFold", "llama.cpp", "Ollama", "TensorRT-LLM",
                                  "NIM (vLLM)", "NIM (SGLang)", "vLLM"])
        average = ["average_tokens_per_second"]
        self.assertEqual(missing, [
            average, average, average, [*average, "waiting", "cache_pct", "first_count", "p95_ms"],
            ["waiting", "cache_pct", "first_count", "p95_ms"], ["tokens_per_second"], average, average, average])
        self.assertEqual(averaged, ["tokens_per_second", "cache_pct"])
        earlier = self.browser.script("""
            const state = window.cendele
            const current = state.snapshot
            const added = ["running", "averaged", "average_tokens_per_second", "kind"]
            state.snapshot = JSON.parse(JSON.stringify(current), (key, value) => added.includes(key) ? undefined : value)
            document.dispatchEvent(new CustomEvent("cendele:history", {detail: state.snapshot}))
            const engine = document.querySelector('[data-inference] [data-engine="0"]')
            const shown = [document.querySelector("[data-inference-source]").innerText.split(" · ")[1],
                document.querySelector("[data-inference-totals]").innerText,
                engine.querySelector("[data-rate]").innerText, engine.querySelector("[data-running]").innerText]
            state.snapshot = current
            return shown
        """)
        self.assertEqual(earlier, ["vLLM", "Total · 42 tokens/s · 1 waiting", "42 tokens/s", "Unavailable"])


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
