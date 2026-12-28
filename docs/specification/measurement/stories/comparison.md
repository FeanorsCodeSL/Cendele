# Compare the cost of the two deployments
[Measurement](../README.md) · [User stories](../../stories.md)

Product contract for offline comparison of monitoring overhead across Hub locations, paired with the tests that prove each acceptance criterion.

## User Stories

### Measurement of monitoring overhead

#### COST-01 — Know the monitoring cost

**Story.** As the administrator, I want a measured comparison of monitoring overhead with the Hub in either location, so that I can choose where to run it without slowing inference.

- **AC1:** Given at least three comparable monitoring-off and monitoring-on pairs for a steady or outage scenario that alternate which half runs first and a matching empty Hub measurement for that location, when I run the comparison, then the report preserves every recorded trial, computes each pair's change in generation speed and first-token latency with the same direction regardless of run order, and summarizes the minimum, maximum, and average variation across pairs.
- **AC2:** Given trials collected across different Hub locations or different operating scenarios, when I run the comparison, then each location and scenario stays in its own comparison group and unmatched runs are never pooled together.
- **AC3:** Given monitored trials that record each Spark, each agent, the Hub, supporting containers, and any active browser tabs alongside missed monitoring readings, when I run the comparison, then the report keeps every role's resource breakdown and missed reading count separate.
- **AC4:** Given an otherwise matched steady or outage comparison with a separate empty Hub measurement where an agent meets or exceeds its memory, processor, or network traffic target or the empty Hub meets or exceeds its memory target, when I run the comparison, then the report flags each missed target on that role while keeping the comparison matched and showing the measured changes in generation speed and first-token latency.
- **AC5:** Given one agent with an unmeasured processor time or network traffic direction and another agent with measured zero values, when I run the comparison, then the unmeasured values stay unknown and make the comparison inconclusive while the measured zeros stay valid zeros.
- **AC6:** Given a steady or outage pair that is missing its baseline or first-token latency, has fewer than twenty completed requests, omits a required machine, agent, or browser measurement, or changes the workload, model, or measured machines between halves or repetitions, when I run the comparison, then that pair produces no inference change and the comparison is marked inconclusive with the reasons.
- **AC7:** Given a comparison group with fewer than three complete pairs, no valid empty Hub measurement for its location, consecutive pairs that do not alternate which half runs first, trial order that contradicts the recorded execution sequence, or a duplicate baseline half, when I run the comparison, then the comparison is marked inconclusive and explains why.
- **AC8:** Given matched idle trials with no inference requests, when I run the comparison, then the group is matched and reports no first-token latency change.
- **AC9:** Given malformed or invalid trial input, an incomplete comparison command, or a report destination that already exists, when I run the comparison, then the tool refuses to publish a report and leaves the input file unchanged.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| COST-01 | AC1 | `tests/cases/COST-01.py::Comparison.test_paired_differences_keep_their_sign_when_monitoring_runs_first`, `tests/blood/measurement/measure/report_tests.blood` (`run order leaves the sign of the measured change intact`), `tests/live/COST-01.py::check` |
| COST-01 | AC2 | `tests/cases/COST-01.py::Comparison.test_unmatched_conditions_are_never_pooled_across_placements_or_scenarios`, `tests/live/COST-01.py::check` |
| COST-01 | AC3 | `tests/cases/COST-01.py::Comparison.test_paired_differences_keep_their_sign_when_monitoring_runs_first`, `tests/cases/COST-01.py::Comparison.test_each_strict_limit_preserves_inference_and_other_resource_scopes`, `tests/live/COST-01.py::check` |
| COST-01 | AC4 | `tests/cases/COST-01.py::Comparison.test_each_strict_limit_preserves_inference_and_other_resource_scopes`, `tests/blood/measurement/measure/report_tests.blood` (`equal target values miss while a missing direction prevents a traffic verdict`) |
| COST-01 | AC5 | `tests/cases/COST-01.py::Comparison.test_unknown_direction_and_cpu_time_remain_distinct_from_zero`, `tests/blood/measurement/measure/report_tests.blood` (`equal target values miss while a missing direction prevents a traffic verdict`) |
| COST-01 | AC6 | `tests/cases/COST-01.py::Comparison.test_missing_and_changed_halves_do_not_create_deltas`, `tests/cases/COST-01.py::Comparison.test_incomplete_middle_pair_preserves_alternation_and_avoids_spurious_order_reasons`, `tests/cases/COST-01.py::Comparison.test_repetitions_with_changed_conditions_cannot_form_one_comparison`, `tests/cases/COST-01.py::Comparison.test_insufficient_requests_and_incomplete_resource_scopes`, `tests/cases/COST-01.py::Comparison.test_truenas_cost_is_required_in_both_halves_even_with_three_complete_sparks`, `tests/blood/measurement/measure/report_tests.blood` (`a repeated pair with different hosts cannot contribute to the range`, `a missing half does not emit invalid_order or false non_alternating_order`) |
| COST-01 | AC7 | `tests/cases/COST-01.py::Comparison.test_unmatched_conditions_are_never_pooled_across_placements_or_scenarios`, `tests/cases/COST-01.py::Comparison.test_incomplete_middle_pair_preserves_alternation_and_avoids_spurious_order_reasons`, `tests/cases/COST-01.py::Comparison.test_order_must_alternate_even_when_each_pair_has_both_halves`, `tests/cases/COST-01.py::Comparison.test_pair_labels_cannot_contradict_the_recorded_execution_order`, `tests/blood/measurement/measure/report_tests.blood` (`an extra baseline cannot inflate the matched count`, `a missing half does not emit invalid_order or false non_alternating_order`) |
| COST-01 | AC8 | `tests/live/COST-01.py::check` |
| COST-01 | AC9 | `tests/cases/COST-01.py::Comparison.test_bad_input_and_command_refuse_to_publish_a_report`, `tests/cases/COST-01.py::Comparison.test_failed_report_write_removes_partial_output_so_retry_succeeds`, `tests/blood/measurement/measure/report_tests.blood` (`write_report stages exclusively, preserves original errors and protects concurrent writers`) |
