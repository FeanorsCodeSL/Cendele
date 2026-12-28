import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from hub import native_arch
from measurement import COMMAND, SECONDS, compare, empty_hub, trials

STORY = "STORY:COST-01"


def report(rows: list[dict]) -> dict:
    return json.loads(compare(json.dumps(rows)))


def by_name(items: list[dict]) -> dict:
    return {item["name"]: item for item in items}


class Comparison(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = trials("spark", "steady-2")
        self.empty = empty_hub("spark")

    def test_paired_differences_keep_their_sign_when_monitoring_runs_first(self) -> None:
        self.rows[1]["missed"] = 7
        measurements = [*self.rows, self.empty]
        result = report(measurements)
        self.assertEqual([entry["trial"] for entry in result["trials"]], measurements)
        group, = result["groups"]
        self.assertEqual((group["placement"], group["scenario"]), ("spark", "steady-2"))
        self.assertEqual((group["status"], group["matched"]), ("matched", 3))
        deltas = {p["pair"]: (p["generation_delta_tps"], p["first_token_delta_ms"]) for p in group["pairs"]}
        self.assertEqual(deltas, {"a": (-1.25, 10.5), "b": (1.5, -1.5), "c": (-3.25, 3)})
        self.assertEqual(group["generation_delta_tps"], {"min": -3.25, "max": 1.5, "mean": -1})
        self.assertEqual(group["first_token_delta_ms"], {"min": -1.5, "max": 10.5, "mean": 4})

    def test_each_strict_limit_preserves_inference_and_other_resource_scopes(self) -> None:
        costs = by_name(self.rows[1]["costs"])
        costs["agent-north"]["peak_mib"] = 10
        costs["agent-east"]["cpu_s"] = 4.5
        costs["agent-west"]["rx_bytes"] = SECONDS * 3072
        self.empty["costs"][0]["peak_mib"] = 30
        result = report([*self.rows, self.empty])
        group, = result["groups"]
        self.assertEqual(group["status"], "matched")
        self.assertEqual(group["generation_delta_tps"]["mean"], -1)
        self.assertEqual(group["first_token_delta_ms"]["mean"], 4)
        usage = by_name(result["trials"][1]["resources"])
        self.assertEqual(set(usage), set(costs))
        self.assertEqual(usage["agent-east"]["cpu_percent"], 0.5)
        self.assertEqual(usage["agent-west"]["wire_kib_s"], 5)
        self.assertEqual(usage["agent-north"]["cpu_percent"], 0.25)
        self.assertEqual(usage["agent-north"]["wire_kib_s"], 3.5)
        self.assertEqual({name: row["misses"] for name, row in usage.items() if row["misses"]},
                         {"agent-north": ["rss"], "agent-east": ["cpu"], "agent-west": ["wire"]})
        empty = by_name(result["trials"][-1]["resources"])
        self.assertEqual(empty["unpaired"]["misses"], ["rss"])
        self.assertEqual(empty["service"]["misses"], [])

    def test_unknown_direction_and_cpu_time_remain_distinct_from_zero(self) -> None:
        costs = by_name(self.rows[1]["costs"])
        costs["agent-north"].update(rx_bytes=None, cpu_s=None)
        costs["agent-east"].update(rx_bytes=0, tx_bytes=0, cpu_s=0)
        result = report([*self.rows, self.empty])
        usage = by_name(result["trials"][1]["resources"])
        missing, zero = usage["agent-north"], usage["agent-east"]
        self.assertIsNone(missing["wire_kib_s"])
        self.assertIsNone(missing["cpu_percent"])
        self.assertCountEqual(missing["unknown"], ["wire", "cpu"])
        self.assertEqual((zero["wire_kib_s"], zero["cpu_percent"], zero["unknown"]), (0, 0, []))
        self.assert_inconclusive(result["groups"][0], "incomplete_costs")

    def test_missing_and_changed_halves_do_not_create_deltas(self) -> None:
        self.rows[2]["workload"] = "different-replay"
        self.rows[5]["first_token_ms"] = None
        group, = report([*self.rows[1:], self.empty])["groups"]
        self.assertEqual((group["status"], group["matched"]), ("inconclusive", 0))
        self.assertIsNone(group["generation_delta_tps"])
        self.assertIsNone(group["first_token_delta_ms"])
        pairs = {p["pair"]: p for p in group["pairs"]}
        for pair, reason in [("a", "missing_baseline"), ("b", "changed_workload"), ("c", "missing_inference")]:
            with self.subTest(pair=pair):
                self.assertIn(reason, pairs[pair]["reasons"])
                self.assertIsNone(pairs[pair]["generation_delta_tps"])
                self.assertIsNone(pairs[pair]["first_token_delta_ms"])
        self.assertNotIn("invalid_order", pairs["a"]["reasons"])
        self.assertNotIn("non_alternating_order", group["reasons"])

    def test_incomplete_middle_pair_preserves_alternation_and_avoids_spurious_order_reasons(self) -> None:
        for drop_index, expected_missing in ((2, "missing_monitored"), (3, "missing_baseline")):
            with self.subTest(drop_index=drop_index):
                rows = [row for index, row in enumerate(self.rows) if index != drop_index]
                group, = report([*rows, self.empty])["groups"]
                pairs = {p["pair"]: p for p in group["pairs"]}
                self.assertEqual(pairs["b"]["reasons"], [expected_missing])
                self.assertNotIn("invalid_order", group["reasons"])
                self.assertNotIn("non_alternating_order", group["reasons"])
                self.assertEqual((group["status"], group["matched"]), ("inconclusive", 2))
        non_alt = [row.copy() for index, row in enumerate(self.rows) if index != 2]
        non_alt[2]["order"] = 1
        group, = report([*non_alt, self.empty])["groups"]
        pairs = {p["pair"]: p for p in group["pairs"]}
        self.assertEqual(pairs["b"]["reasons"], ["missing_monitored"])
        self.assertNotIn("invalid_order", group["reasons"])
        self.assertIn("non_alternating_order", group["reasons"])

    def test_failed_report_write_removes_partial_output_so_retry_succeeds(self) -> None:
        source = json.dumps([*self.rows, self.empty])
        user = ("--user", f"{os.getuid()}:{os.getgid()}") if hasattr(os, "getuid") else ()
        root = Path(".artifacts").resolve()
        root.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=root) as folder:
            Path(folder, "trials.json").write_bytes(source.encode("utf-8"))
            script = (
                "dd if=/dev/zero of=/out/filler bs=1024 count=60 2>/dev/null; "
                "cendele measure compare --input /data/trials.json --output /out/report.json; "
                "rc1=$?; "
                "after_fail=$(ls -A /out | tr '\\n' ','); "
                "rm -f /out/filler; "
                "cendele measure compare --input /data/trials.json --output /out/report.json; "
                "rc2=$?; "
                "after_retry=$(ls -A /out | tr '\\n' ','); "
                "echo \"rc1=$rc1 after_fail=$after_fail rc2=$rc2 after_retry=$after_retry\"; "
                "if [ \"$rc2\" = 0 ]; then cat /out/report.json; fi"
            )
            result = subprocess.run(
                ["docker", "run", "--rm", "--network", "none", *user,
                 "-v", f"{folder}:/data:ro",
                 "--mount", "type=tmpfs,destination=/out,tmpfs-size=65536",
                 "--entrypoint", "sh", os.environ["CENDELE_MEASURE"], "-c", script],
                capture_output=True, text=True, encoding="utf-8", check=True,
            )
            status, _, payload = result.stdout.partition("\n")
            self.assertEqual(status.strip(), "rc1=1 after_fail=filler, rc2=0 after_retry=report.json,")
            group, = json.loads(payload)["groups"]
            self.assertEqual((group["status"], group["matched"]), ("matched", 3))

    def test_unmatched_conditions_are_never_pooled_across_placements_or_scenarios(self) -> None:
        other_tabs = trials("spark", "steady-0")
        other_host = trials("truenas", "steady-2")
        result = report([*self.rows[:4], *other_tabs[:2], *other_host, self.empty])
        groups = {(g["placement"], g["scenario"]): g for g in result["groups"]}
        self.assertEqual(len(groups), 3)
        for scenario, count in [("steady-2", 2), ("steady-0", 1)]:
            group = groups["spark", scenario]
            self.assertEqual(group["matched"], count)
            self.assert_inconclusive(group, "fewer_than_three_pairs")
        self.assert_inconclusive(groups["truenas", "steady-2"], "incomplete_empty_hub")

    def test_order_must_alternate_even_when_each_pair_has_both_halves(self) -> None:
        self.rows[2], self.rows[3] = self.rows[3], self.rows[2]
        self.rows[2]["order"], self.rows[3]["order"] = 1, 2
        group, = report([*self.rows, self.empty])["groups"]
        self.assert_inconclusive(group, "non_alternating_order")

    def test_repetitions_with_changed_conditions_cannot_form_one_comparison(self) -> None:
        for row in self.rows[-2:]:
            row["model"] = "Oak"
        group, = report([*self.rows, self.empty])["groups"]
        self.assert_inconclusive(group, "changed_model")

    def test_insufficient_requests_and_incomplete_resource_scopes(self) -> None:
        self.rows[0]["requests"] = 19
        self.rows[1]["requests"] = 20
        self.rows[2]["costs"] = [c for c in self.rows[2]["costs"] if c["kind"] != "browser"]
        self.rows[5]["costs"] = [c for c in self.rows[5]["costs"] if c["name"] != "agent-east"]
        group, = report([*self.rows, self.empty])["groups"]
        self.assertEqual(group["matched"], 0)
        self.assert_inconclusive(group, "insufficient_requests")
        self.assert_inconclusive(group, "incomplete_costs")

    def test_pair_labels_cannot_contradict_the_recorded_execution_order(self) -> None:
        for i, j in [(0, 1), (1, 2)]:
            with self.subTest(swapped=(i, j)):
                rows = self.rows.copy()
                rows[i], rows[j] = rows[j], rows[i]
                group, = report([*rows, self.empty])["groups"]
                self.assertEqual(group["status"], "inconclusive")
                self.assertTrue(group["reasons"])

    def test_truenas_cost_is_required_in_both_halves_even_with_three_complete_sparks(self) -> None:
        rows = trials("truenas", "steady-0")
        for row in rows:
            row["costs"] = [c for c in row["costs"] if c["name"] != "nas"]
        group, = report([*rows, empty_hub("truenas")])["groups"]
        self.assert_inconclusive(group, "incomplete_costs")
        self.assertEqual(group["matched"], 0)

    def test_bad_input_and_command_refuse_to_publish_a_report(self) -> None:
        source = json.dumps([*self.rows, self.empty])
        self.rows[0]["costs"][0]["tx_bytes"] = -1
        for problem, content in [("truncated", source[:-1]), ("non-array", "{}"),
                                 ("negative counter", json.dumps([*self.rows, self.empty]))]:
            with self.subTest(problem=problem):
                compare(content, reject=True)
        compare(source, command=COMMAND[:-2], reject=True)
        compare(source, command=(*COMMAND[:-1], COMMAND[3]), reject=True)

    def assert_inconclusive(self, group: dict, reason: str) -> None:
        self.assertEqual(group["status"], "inconclusive")
        reasons = [*group["reasons"], *(r for pair in group["pairs"] for r in pair["reasons"])]
        self.assertIn(reason, reasons)


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
