# Measurement
[System specification](../README.md)

Offline comparison of operator-collected monitoring overhead trials across Hub placements; read this capability when changing the comparison CLI, validation or target rules, or the physical-hardware trial procedure. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

The standalone offline comparison CLI (`cendele measure compare`) under `src/measurement/**` — including trial record validation, per-role resource rate calculation, agent and empty-Hub target checks, paired off/on grouping, and JSON report generation — together with the authorized physical-hardware collection procedure in [tests/hardware/protocol.md](../../../tests/hardware/protocol.md).

## How it behaves

- Validates a local JSON array of `1`–`512` trial records against structural and numeric bounds before staging a pretty-printed report in a private mode-`0600` sibling temporary file, publishing it exclusively to a new path without overwriting an existing destination, and performing best-effort temporary-file cleanup ([CLI and input validation](comparison.md#cli-and-input-validation)).
- Assesses each trial's elapsed duration, sample counts, missed observations, inference counts, and role scopes, keeping missing readings distinct from measured zero ([Trial assessment and resource targets](comparison.md#trial-assessment-and-resource-targets)).
- Computes per-scope CPU, receive, transmit, and wire rates and records strict agent and empty-Hub target misses without invalidating comparable trials or suppressing inference deltas ([Trial assessment and resource targets](comparison.md#trial-assessment-and-resource-targets)).
- Groups repetitions by placement and scenario, pairs alternating baseline and monitored halves, requires at least three matched pairs plus a matching empty-Hub trial, and marks incomplete, contradictory, or inconsistent comparisons inconclusive ([Grouping and comparison](comparison.md#grouping-and-comparison)).
- Collects authorized physical-hardware trials outside the Hub volume and repository according to the [trial protocol](../../../tests/hardware/protocol.md), keeping local rehearsals separate from hardware claims.

## Where to change it

| Change | Start in |
|---|---|
| `measure` role package manifest and entry point | `src/measurement/package.blood` |
| CLI argument parsing, 4 MiB input read limit, exit codes, and exclusive `0600` staged report publication with best-effort temporary-file cleanup | `src/measurement/main.blood` |
| Input `Trial` and `Cost` schemas and exit-`2` hard validation rules | `src/measurement/records.blood` |
| Trial assessment reasons, scope completeness rules, rate formulas, and target limits | `src/measurement/resources.blood` |
| `Report`, `Group`, `Pair`, and `Spread` schemas, pairing, alternation, repetition checks, and empty-Hub checks | `src/measurement/report.blood` |
| Physical-hardware collection, counter sampling, and close-out procedure | `tests/hardware/protocol.md` |

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Compare trial records](comparison.md) | `src/measurement/package.blood`, `src/measurement/main.blood`, `src/measurement/records.blood`, `src/measurement/resources.blood`, `src/measurement/report.blood` | `tests/blood/measurement/measure/report_tests.blood`, `tests/cases/COST-01.py`, `tests/live/COST-01.py`, `tests/support/measurement.py` |
| [Paired monitoring trials](../../../tests/hardware/protocol.md) | `tests/hardware/protocol.md` | `tests/live/COST-01.py` (offline CLI rehearsal only; physical trials require operator authorization) |

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| Paired inference deltas keep the monitored-minus-baseline sign regardless of run order and expose min, max, and mean spreads | Compare alternating off/on and on/off pairs and inspect pair indices, deltas, and group spreads | `tests/cases/COST-01.py::Comparison.test_paired_differences_keep_their_sign_when_monitoring_runs_first`, `tests/blood/measurement/measure/report_tests.blood` (`run order leaves the sign of the measured change intact`) |
| Strict agent and empty-Hub target misses are flagged per scope while matched status and inference deltas stay intact | Supply boundary readings (`10` MiB, `0.5%`, `5` KiB/s for agent; `30` MiB for empty Hub) and check per-scope misses, `status == "matched"`, and inference delta means | `tests/cases/COST-01.py::Comparison.test_each_strict_limit_preserves_inference_and_other_resource_scopes`, `tests/blood/measurement/measure/report_tests.blood` (`equal target values miss while a missing direction prevents a traffic verdict`) |
| Unknown measurements stay distinct from measured zero and mark the group inconclusive | Compare `null` network and CPU readings against explicit `0` readings on another agent | `tests/cases/COST-01.py::Comparison.test_unknown_direction_and_cpu_time_remain_distinct_from_zero`, `tests/blood/measurement/measure/report_tests.blood` (`equal target values miss while a missing direction prevents a traffic verdict`) |
| Unmatched placements or scenarios, missing halves, changed conditions or scopes, duplicate halves, non-alternating or contradictory order, insufficient requests, missing host/role scopes, or fewer than three matched pairs mark the group inconclusive with accurate reasons | Run incomplete, swapped, duplicate, unpooled, or changed-condition trials and inspect `status`, `matched`, deltas, and `reasons` | `tests/cases/COST-01.py::Comparison.test_missing_and_changed_halves_do_not_create_deltas`, `tests/cases/COST-01.py::Comparison.test_incomplete_middle_pair_preserves_alternation_and_avoids_spurious_order_reasons`, `tests/cases/COST-01.py::Comparison.test_unmatched_conditions_are_never_pooled_across_placements_or_scenarios`, `tests/cases/COST-01.py::Comparison.test_order_must_alternate_even_when_each_pair_has_both_halves`, `tests/cases/COST-01.py::Comparison.test_repetitions_with_changed_conditions_cannot_form_one_comparison`, `tests/cases/COST-01.py::Comparison.test_insufficient_requests_and_incomplete_resource_scopes`, `tests/cases/COST-01.py::Comparison.test_pair_labels_cannot_contradict_the_recorded_execution_order`, `tests/cases/COST-01.py::Comparison.test_truenas_cost_is_required_in_both_halves_even_with_three_complete_sparks`, `tests/blood/measurement/measure/report_tests.blood` (`a repeated pair with different hosts cannot contribute to the range`, `an extra baseline cannot inflate the matched count`, `a missing half does not emit invalid_order or false non_alternating_order`) |
| Malformed input, invalid CLI flags, an existing output path, or a failed write/close/link fails without modifying input, publishing a partial report, or deleting another writer's report | Run the CLI with truncated JSON, non-array JSON, negative counters, incomplete arguments, an existing output path, or an out-of-space output mount followed by retry, plus simulated write/close/concurrent-link failures | `tests/cases/COST-01.py::Comparison.test_bad_input_and_command_refuse_to_publish_a_report`, `tests/cases/COST-01.py::Comparison.test_failed_report_write_removes_partial_output_so_retry_succeeds`, `tests/blood/measurement/measure/report_tests.blood` (`write_report stages exclusively, preserves original errors and protects concurrent writers`) |
| Offline rehearsal exercises both placements, all six scenarios, and `null` idle latency without claiming physical hardware impact | Run the release CLI with networking disabled across 74 synthetic trials and verify all 12 groups and rehearsal metadata | `tests/live/COST-01.py::check`, `tests/live/COST-01.py::main` |

## Surface

| Entry point | Authorization | Side effects | Response |
|---|---|---|---|
| `cendele measure compare --input TRIALS --output REPORT` | None; offline local CLI with no network, Hub, or credential access | Reads regular file `TRIALS` (at most 4 MiB) without modifying it; stages `REPORT` in a private mode-`0600` sibling temporary file, links `REPORT` exclusively without overwriting an existing path or unlinking `REPORT`, and performs best-effort removal of the temporary file | Writes pretty-printed JSON `Report` to `REPORT`; empty stdout; diagnostic line on stderr on failure; exit `0` on success, `1` on read/size/write/close/link I/O error, `2` on usage, JSON decode, trial count, or validation error |

## Architectural decisions

- [Compare inference with matched monitoring trials](../../adr/0009-paired-overhead-evidence.md)

## Topics

- [Compare trial records](comparison.md): CLI arguments, input validation, resource rate formulas, target limits, pairing, and output report schema.
