# Show throughput, queue, cache and meaningful first-token latency
[Inference](../README.md) · [User stories](../../stories.md)

Product contract for viewing generation speed, waiting requests, attention cache usage, one-minute first-token latency estimates, eligible cluster totals for discovered services, and the same numbers for every engine.

## User Stories

### Read generation, queue, cache and latency

#### RATE-01 — Understand model performance

**Story.** As the administrator, I want generation speed, waiting requests, cache use and time to first token for each service, so that I can tell whether people are waiting longer for replies.

- **AC1:** Given a serving endpoint producing 42 tokens per second under two model names, when I view model performance, then that service is counted once at 42 tokens per second, a second distinct eligible service producing 26 tokens per second raises the cluster total to 68, and an idle eligible service shows a measured zero rather than missing data.
- **AC2:** Given one or more serving engines with active traffic, when I view model performance, then I see each engine's generation rate, waiting request count, and percentage of attention cache used, and a service with separate engines sums their rates and waiting queues while keeping cache percentages separate.
- **AC3:** Given overlapping service-wide and per-engine readings, conflicting duplicate readings, a counter reset, a service restart, a reporting gap, or an out-of-range counter or cache reading, when I view model performance, then the affected rate, queue, or cache total is withheld as unavailable instead of spiking or double-counting while independent valid readings remain visible.
- **AC4:** Given a continuous one-minute stream of first-token observations even with minor arrival timing variations, when I view model performance before 20 first tokens have arrived and again once at least 20 first tokens arrive within bounded latency intervals, then fewer than 20 observations withhold the latency estimate as insufficient data while showing the observation count, and at least 20 observations display the estimated 95th-percentile time to first token in milliseconds.
- **AC5:** Given a reporting gap, a counter reset, missing or inconsistent latency intervals, conflicting duplicate latency intervals, or a 95th-percentile result above the highest bounded latency interval, when I read model performance from the Hub or watch a live counter reset in the browser, then the Hub withholds the latency estimate while keeping the one-minute observation count when known and keeping valid generation rates intact, a live counter reset shows the rate as unavailable in the browser, and the latency estimate recovers after a full uninterrupted minute of valid readings.

### Compare different engines

#### RATE-02 — Compare engines on the same terms

**Story.** As the administrator, I want the same numbers for every engine, so that I can compare them.

- **AC1:** Given services run by different engines, when I view model performance, then speed, requests in progress, queue, KV cache and time to first token appear under the same names and units for each one, its engine is named, a number the engine does not give reads "Not reported" instead of zero, and a number that should be there and is missing reads "Unavailable" and marks the totals partial.
- **AC2:** Given an engine that counts tokens while it generates, when I view model performance, then I see its live speed, and a restart or an uncertain count leaves a gap instead of a spike.
- **AC3:** Given an engine that counts tokens only when a request finishes, when I view model performance, then after one uninterrupted minute I see its averaged speed labelled as a one-minute average, and the cluster's live speed leaves it out and says so without being marked partial.
- **AC4:** Given an engine reading a long prompt, when I view model performance, then it shows a request in progress beside a measured zero speed.
- **AC5:** Given a Spark confirms a service has stopped, when I view model performance, then the service leaves the live cards and totals. If it was the last service, the panel disappears. Selecting an earlier second still shows its readings on both the overview and Spark detail.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| RATE-01 | AC1 | `tests/blood/inference/hub/series_tests.blood` (`an eligible service contributes once across aliases, repeated keys and repeated rows`, `no eligible rate stays unknown while an eligible idle service has measured zero`), `tests/cases/RATE-01.py` (`Performance.test_aliases_and_independent_runs`), `tests/live/RATE-01.py` (`main`) |
| RATE-01 | AC2 | `tests/cases/RATE-01.py` (`Performance.test_aliases_and_independent_runs`, `Performance.test_engines_and_resets`), `tests/live/RATE-01.py` (`main`) |
| RATE-01 | AC3 | `tests/blood/inference/hub/series_tests.blood` (`conflicting sources cannot inflate a confirmed contribution`, `matching duplicates collapse and overlapping engine and service scopes stay separate`, `a sequence gap or changed session invalidates rates independently of gauges`, `an invalid counter and out of range cache cannot mask a disjoint valid engine`), `tests/cases/RATE-01.py` (`Performance.test_engines_and_resets`, `Performance.test_overlap_and_conflicting_sources`), `tests/live/RATE-01.py` (`main`) |
| RATE-01 | AC4 | `tests/cases/RATE-01.py` (`Performance.test_latency_uses_source_ticks`), `tests/live/RATE-01.py` (`main`) |
| RATE-01 | AC5 | `tests/blood/inference/hub/histogram_tests.blood` (`a non-cumulative increment invalidates the percentile even when both endpoint snapshots are valid`, `conflicting duplicate buckets or gauges leave independent counters available`), `tests/cases/RATE-01.py` (`Performance.test_latency_uses_source_ticks`, `Performance.test_histogram_failures_are_local`), `tests/live/RATE-01.py` (`main`) |
| RATE-02 | AC1 | `tests/blood/inference/hub/unified_tests.blood` (`RATE-02 a reading the engine never gives leaves totals whole and a missing one makes them partial`, `RATE-02 an agent that never sends requests in progress withholds only that total`, `RATE-02 a conflicting or unsafe count in progress is withheld and marks the service partial`), `tests/cases/RATE-02.py` (`UnifiedNumbers.test_mixed_engines_share_names_units_totals_and_a_selected_second`, `UnifiedNumbers.test_a_missing_reading_differs_from_one_the_engine_never_gives`, `UnifiedNumbers.test_the_browser_names_every_engine_and_accepts_a_snapshot_without_unified_fields`), `tests/live/RATE-02.py` (`main`) |
| RATE-02 | AC2 | `tests/cases/RATE-02.py` (`UnifiedNumbers.test_mixed_engines_share_names_units_totals_and_a_selected_second`, `UnifiedNumbers.test_resets_and_withheld_counts_leave_a_gap_and_recover`), `tests/live/RATE-02.py` (`main`) |
| RATE-02 | AC3 | `tests/blood/inference/hub/average_tests.blood`, `tests/blood/inference/hub/unified_tests.blood` (`RATE-02 an averaged service is counted apart and leaves the live total whole`), `tests/cases/RATE-02.py` (`UnifiedNumbers.test_mixed_engines_share_names_units_totals_and_a_selected_second`, `UnifiedNumbers.test_an_averaged_service_restarts_its_minute_on_a_new_run`), `tests/live/RATE-02.py` (`main`) |
| RATE-02 | AC4 | `tests/blood/inference/hub/unified_tests.blood` (`RATE-02 a request whose prompt is being read is in progress at a measured zero speed`), `tests/cases/RATE-02.py` (`UnifiedNumbers.test_mixed_engines_share_names_units_totals_and_a_selected_second`), `tests/live/RATE-02.py` (`main`) |
| RATE-02 | AC5 | `tests/cases/RATE-02.py` (`UnifiedNumbers.test_last_stop_clears_cards_and_keeps_earlier_readings`), `tests/cases/VIEW-02.py` (`SeveralModels.test_a_stop_on_one_spark_rescales_the_chart_until_an_earlier_selection`), `tests/cases/GROUP-02.py` (`SeveralGroups.test_stopped_head_releases_its_port_and_a_new_run_needs_a_new_decision`), `tests/cases/PAIR-01.py` (`Registration.test_only_disjoint_bounded_stop_markers_survive_admission`) |
