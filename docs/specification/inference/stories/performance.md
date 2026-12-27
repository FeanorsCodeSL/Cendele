# Show throughput, queue, cache and meaningful first-token latency
[Inference](../README.md) · [User stories](../../stories.md)

Product contract for viewing generation speed, waiting requests, attention cache usage, one-minute first-token latency estimates, and eligible cluster totals for discovered services.

## User Stories

### Read generation, queue, cache and latency

#### RATE-01 — Understand model performance

**Story.** As the administrator, I want generation speed, waiting requests, cache use and time to first token for each service, so that I can tell whether people are waiting longer for replies.

- **AC1:** Given a serving endpoint producing 42 tokens per second under two model names, when I view model performance, then that service is counted once at 42 tokens per second, a second distinct eligible service producing 26 tokens per second raises the cluster total to 68, and an idle eligible service shows a measured zero rather than missing data.
- **AC2:** Given one or more serving engines with active traffic, when I view model performance, then I see each engine's generation rate, waiting request count, and percentage of attention cache used, and a service with separate engines sums their rates and waiting queues while keeping cache percentages separate.
- **AC3:** Given overlapping service-wide and per-engine readings, conflicting duplicate readings, a counter reset, a service restart, a reporting gap, or an out-of-range counter or cache reading, when I view model performance, then the affected rate, queue, or cache total is withheld as unavailable instead of spiking or double-counting while independent valid readings remain visible.
- **AC4:** Given a continuous one-minute stream of first-token observations even with minor arrival timing variations, when fewer than 20 first tokens arrive the latency estimate is withheld as insufficient data while the observation count is shown, and once at least 20 first tokens arrive within bounded latency intervals the estimated 95th-percentile time to first token is displayed in milliseconds.
- **AC5:** Given a reporting gap, a counter reset, missing or inconsistent latency intervals, conflicting duplicate latency intervals, or a 95th-percentile result above the highest bounded latency interval, when I view model performance, then the latency estimate is withheld as unavailable or insufficient data while the one-minute observation count stays visible when known, valid generation rates stay visible, and the latency estimate recovers after a full uninterrupted minute of valid readings.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| RATE-01 | AC1 | `tests/blood/inference/hub/series_tests.blood` (`an eligible service contributes once across aliases, repeated keys and repeated rows`, `no eligible rate stays unknown while an eligible idle service has measured zero`), `tests/cases/RATE-01.py` (`Performance.test_aliases_and_independent_runs`), `tests/live/RATE-01.py` (`main`) |
| RATE-01 | AC2 | `tests/cases/RATE-01.py` (`Performance.test_aliases_and_independent_runs`, `Performance.test_engines_and_resets`), `tests/live/RATE-01.py` (`main`) |
| RATE-01 | AC3 | `tests/blood/inference/hub/series_tests.blood` (`conflicting sources cannot inflate a confirmed contribution`, `matching duplicates collapse and overlapping engine and service scopes stay separate`, `a sequence gap or changed session invalidates rates independently of gauges`, `an invalid counter and out of range cache cannot mask a disjoint valid engine`), `tests/cases/RATE-01.py` (`Performance.test_engines_and_resets`, `Performance.test_overlap_and_conflicting_sources`), `tests/live/RATE-01.py` (`main`) |
| RATE-01 | AC4 | `tests/cases/RATE-01.py` (`Performance.test_latency_uses_source_ticks`), `tests/live/RATE-01.py` (`main`) |
| RATE-01 | AC5 | `tests/blood/inference/hub/histogram_tests.blood` (`a non-cumulative increment invalidates the percentile even when both endpoint snapshots are valid`, `conflicting duplicate buckets or gauges leave independent counters available`), `tests/cases/RATE-01.py` (`Performance.test_latency_uses_source_ticks`, `Performance.test_histogram_failures_are_local`), `tests/live/RATE-01.py` (`main`) |
