import unittest

from history import HistoryCase
from hub import native_arch

STORY = "STORY:RATE-01"
ADDRESS = "127.0.0.1:8000"
SECOND = "127.0.0.1:8100"


def engine(tokens: int, scope: str = "0", waiting: int = 3, cache: float = 0.375) -> dict:
    return {"scope": scope, "tokens": tokens, "waiting": waiting, "cache": cache}


def histogram(tokens: int, counts: tuple[int, int, int], scope: str = "0") -> dict:
    return {
        **engine(tokens, scope),
        "first_count": counts[-1],
        "buckets": [{"upper_seconds": bound, "count": n}
                    for bound, n in zip((0.1, 0.2, None), counts, strict=True)],
    }


def service(*engines: dict, address: str = ADDRESS, generation: str = "deployment-a") -> dict:
    return {
        "endpoint": address, "generation": generation, "names": ["Acorn", "Acorn-chat"],
        "available": True, "engines": engines,
    }


def single(row: dict) -> dict:
    entry, = row["engines"]
    return entry


class Performance(HistoryCase):
    def reading(self, elapsed: int) -> dict:
        inference = self.viewer.snapshot(self.start + elapsed)["inference"]
        return {s["endpoint"]: s for s in inference["services"] if s["id"] == self.agent.id}

    def test_aliases_and_independent_runs(self) -> None:
        for tick in (1, 2):
            self.observe(tick, 1000 * (tick - 1), services=[
                service(engine(tick * 42)),
                service(engine(tick * 26, waiting=0, cache=0.0), address=SECOND),
            ])
        view = self.viewer.snapshot(self.start + 1000)
        rows = view["inference"]["services"]
        self.assertEqual(len(rows), 2)
        rates = {row["endpoint"]: row["tokens_per_second"] for row in rows}
        self.assertEqual(rates, {ADDRESS: 42, SECOND: 26})
        by_address = {row["endpoint"]: single(row) for row in rows}
        self.assertEqual(by_address[ADDRESS]["cache_pct"], 37.5)
        self.assertEqual(by_address[SECOND]["cache_pct"], 0)
        self.assertEqual(by_address[SECOND]["waiting"], 0)
        totals = view["inference"]["totals"]
        if "membership" in view:
            self.assertEqual(totals["tokens_per_second"], 68)
            self.assertEqual(totals["waiting"], 3)
            self.assertFalse(totals["partial"])
        else:
            self.assertIsNone(totals)
        self.assertEqual(self.reading(12000), {})

    def test_engines_and_resets(self) -> None:
        self.observe(1, 0, services=[service(engine(1000), engine(87, "1"))])
        self.assertIsNone(self.reading(0)[ADDRESS]["tokens_per_second"])
        self.observe(2, 1000, services=[service(engine(1042), engine(87, "1", 1, 1.0))])
        result = self.reading(1000)[ADDRESS]
        self.assertEqual((result["tokens_per_second"], result["waiting"]), (42, 4))
        engines = {e["scope"]: (e["tokens_per_second"], e["cache_pct"]) for e in result["engines"]}
        self.assertEqual(engines, {"0": (42, 37.5), "1": (0, 100)})
        for tick, (tokens, run, rate) in enumerate(
            [(5, "deployment-a", None), (6, "deployment-a", 1), (2000, "deployment-b", None),
             (2012, "deployment-b", 12)], 3
        ):
            ms = (tick - 1) * 1000
            self.observe(tick, ms, services=[service(engine(tokens), generation=run)])
            self.assertEqual(single(self.reading(ms)[ADDRESS])["tokens_per_second"], rate)

    def test_overlap_and_conflicting_sources(self) -> None:
        for tick in (1, 2):
            self.observe(tick, 1000 * (tick - 1), services=[
                service(engine(42 * tick, "service"), engine(42 * tick)),
                service(engine(26 * tick), address=SECOND),
                service(engine(26 * tick), address=SECOND),
            ])
        result = self.reading(1000)
        self.assertTrue(result[ADDRESS]["partial"])
        self.assertIsNone(result[ADDRESS]["tokens_per_second"])
        self.assertIsNone(result[ADDRESS]["waiting"])
        self.assertEqual(result[SECOND]["tokens_per_second"], 26)
        self.assertEqual(result[SECOND]["waiting"], 3)
        self.observe(3, 2000, services=[service(engine(10)), service(engine(20))])
        conflict = self.reading(2000)[ADDRESS]
        self.assertTrue(conflict["partial"])
        self.assertIsNone(conflict["tokens_per_second"])
        self.observe(4, 3000, services=[service(engine(2**53, cache=1.5))])
        invalid = single(self.reading(3000)[ADDRESS])
        self.assertIsNone(invalid["tokens_per_second"])
        self.assertIsNone(invalid["cache_pct"])
        self.assertEqual(invalid["waiting"], 3)

    def test_cleared_conflicted_engine_marks_service_and_cluster_totals_partial(self) -> None:
        self.observe(1, 0, services=[service(
            engine(100, "0", waiting=3), engine(100, "1", waiting=0), engine(100, "2", waiting=0),
        )])
        self.observe(2, 1000, services=[service(
            engine(100, "1", waiting=0), engine(100, "2", waiting=0), {"scope": "0"},
        )])
        view = self.viewer.snapshot(self.start + 1000)
        row = self.reading(1000)[ADDRESS]
        self.assertTrue(row["partial"])
        self.assertEqual((row["tokens_per_second"], row["waiting"]), (0, 0))
        self.assertEqual(row["engines"][0]["scope"], "1")
        self.assertEqual(row["engines"][0]["cache_pct"], 37.5)
        by_scope = {entry["scope"]: entry for entry in row["engines"]}
        self.assertIsNone(by_scope["0"]["tokens_per_second"])
        self.assertIsNone(by_scope["0"]["waiting"])
        self.assertIsNone(by_scope["0"]["cache_pct"])
        self.assertIsNone(by_scope["0"]["first_count"])
        self.assertEqual((by_scope["1"]["tokens_per_second"], by_scope["1"]["waiting"]), (0, 0))
        self.assertEqual((by_scope["2"]["tokens_per_second"], by_scope["2"]["waiting"]), (0, 0))
        if "membership" in view:
            self.assertTrue(view["inference"]["totals"]["partial"])

    def test_latency_uses_source_ticks(self) -> None:
        for tick in range(1, 63):
            ms = (tick - 1) * 1000 + (400 if tick % 2 == 0 else 0)
            n = max(0, tick - 42)
            self.observe(tick, ms, services=[service(histogram(tick * 42, (min(18, n), n, n)))])
            if tick in (60, 61, 62):
                record = single(self.reading(ms)[ADDRESS])
                self.assertEqual(record["tokens_per_second"], 42)
                if tick == 60:
                    self.assertIsNone(record["first_count"])
                else:
                    self.assertEqual(record["first_count"], n)
                if tick < 62:
                    self.assertIsNone(record["p95_ms"])
                else:
                    self.assertAlmostEqual(record["p95_ms"], 150)
        self.observe(63, 63000, tick=64, services=[service(histogram(4000, (33, 40, 40)))])
        disrupted = single(self.reading(63000)[ADDRESS])
        self.assertIsNone(disrupted["tokens_per_second"])
        self.assertIsNone(disrupted["p95_ms"])
        for tick in range(65, 125):
            elapsed = tick - 64
            self.observe(tick - 1, (tick - 1) * 1000, tick=tick,
                         services=[service(histogram(4000 + 5 * elapsed, (33, 40 + elapsed, 40 + elapsed)))])
        points = self.at(123000)["points"]
        self.assertAlmostEqual(single(points[61]["inference"][0])["p95_ms"], 150)
        self.assertIsNone(single(points[-2]["inference"][0])["p95_ms"])
        final = single(points[-1]["inference"][0])
        self.assertAlmostEqual(final["p95_ms"], 195)
        self.assertEqual(final["first_count"], 60)
        self.assertEqual(final["tokens_per_second"], 5)

    def test_histogram_failures_are_local(self) -> None:
        for tick in range(1, 62):
            n = tick - 1
            buckets = [
                histogram(tick, (0, 0, 0), "0"),
                histogram(tick, (0, 0, n), "1"),
                histogram(tick, (n, n, n), "2"),
                histogram(tick, (n, n, n), "3"),
                histogram(tick, (n, n, n), "4"),
            ]
            if tick == 29:
                del buckets[2]["buckets"]
                buckets[3] = histogram(tick, (0, 0, 0), "3")
                buckets[4] = histogram(tick, (n, 1, n), "4")
            self.observe(tick, 1000 * n, services=[service(*buckets)])
        engines = self.reading(60000)[ADDRESS]["engines"]
        self.assertEqual(len(engines), 5)
        for entry in engines:
            self.assertIsNone(entry["p95_ms"], entry["scope"])
            self.assertEqual(entry["tokens_per_second"], 1)
        counts = {e["scope"]: e["first_count"] for e in engines}
        self.assertEqual(counts["0"], 0)
        self.assertEqual(counts["1"], 60)


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
