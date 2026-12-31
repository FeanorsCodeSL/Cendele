# Inference
[System specification](../README.md)

Read this for how the Hub derives per-service and per-engine generation rates, one-minute averages for engines that count only finished requests, requests in progress, waiting request queues, KV cache occupancy, one-minute first-token P95 latency estimates, and eligible cluster totals, and how the browser renders them. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

Per-engine and per-service generation rates (`tokens_per_second`), one-minute averages (`average_tokens_per_second`), requests in progress (`running`), waiting request queues (`waiting`), KV cache usage percentages (`cache_pct`), 60-second first-token observation counts (`first_count`) and 95th-percentile latency estimates (`p95_ms`), eligible cluster totals (`inference.totals`), the browser `[data-inference]` performance panel, and the browser home of engine names and never-reported readings (`window.cendele.engineLabel`, `window.cendele.reported`) (`src/inference/**`). Endpoint scraping and service generations belong to [Discovery](../discovery/README.md); worker corroboration and eligibility belong to [Membership](../membership/README.md); overview timeline controls and service-count coverage belong to [Overview](../overview/README.md).

## How it behaves

- A [confirmed stop](../discovery/models.md#confirmed-departure) removes the service from current totals and [performance cards](panel.md). Earlier readings remain selectable.
- [Read service performance](performance.md) derives per-engine generation rates from consecutive source ticks (`tick + 1`, `sequence + 1`, and unchanged agent session generation), scales `0.0..=1.0` cache fractions to percentages, and rejects counters or sums above `9007199254740991`.
- [Read service performance](performance.md) averages `completed` over 60 contiguous seconds for engines that count only finished requests, counts those services in `inference.totals.averaged`, and leaves them out of live speed.
- [Read service performance](performance.md) distinguishes a reading an engine kind never gives, which leaves totals whole, from one that is missing, which makes them partial.
- [Read service performance](performance.md) requires 60 preceding contiguous source ticks of non-decreasing `first_count` to publish `first_count`, and additionally requires 60 transitions of compatible cumulative histogram buckets, at least 20 first tokens, and a finite 95th-percentile bucket to interpolate `p95_ms`.
- [Read service performance](performance.md) collapses identical duplicate service rows, clears conflicting duplicate fields individually, withholds service-level sums when `"service"` and numbered engine scopes overlap, and projects `inference.totals` only when `history_eligible` signals an active membership provider (`"@membership"`).
- [Inference browser panel](panel.md) updates overview and Spark detail cards on `cendele:history` and `cendele:selection`, plots 900-slot SVG sparklines, flags per-metric freshness ages `>= 3000 ms` as stale, names each engine, renders explicit `Insufficient data`, `Not reported`, `Unavailable`, `Service unavailable`, and gap states, and shows `[data-inference-totals]` only live on the overview when cluster totals exist.

## Where to change it

| Change | Start in |
|---|---|
| Feature requirements and Hub hooks (`derive_history`, `project_history`, `overview_panels`, `detail_panels`) | `src/inference/feature.json` |
| Blood package manifest | `src/inference/package.blood` |
| Generation rates, queues, cache scaling, duplicate conflict clearing, scope-overlap withholding, cluster totals, and snapshot projection | `src/inference/series.blood` |
| One-minute average of finished-request tokens | `src/inference/average.blood` |
| Engine display names and the readings each engine kind never gives | `src/inference/assets/inference.js`; `sends_waiting` in `src/inference/series.blood` |
| Histogram bucket compatibility, 60-second `first_count`, and P95 linear interpolation | `src/inference/histogram.blood` |
| Server-rendered `[data-inference]` panel markup, indicator templates, and SVG containers | `src/inference/panel.blood` |
| Browser card rendering, 900-slot SVG sparklines, stale/insufficient/gap text, and totals visibility | `src/inference/assets/inference.js` |
| Panel grid layout, tabular numerals, sparkline strokes, warning colors, and disconnected styling | `src/inference/assets/inference.css` |

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Read service performance](performance.md) | `src/inference/package.blood`, `src/inference/feature.json`, `src/inference/series.blood`, `src/inference/histogram.blood`, `src/inference/average.blood` | `tests/blood/inference/hub/series_tests.blood`, `tests/blood/inference/hub/histogram_tests.blood`, `tests/blood/inference/hub/average_tests.blood`, `tests/blood/inference/hub/unified_tests.blood`, `tests/cases/RATE-01.py`, `tests/cases/RATE-02.py` |
| [Inference browser panel](panel.md) | `src/inference/panel.blood`, `src/inference/assets/inference.js`, `src/inference/assets/inference.css` | `tests/cases/RATE-02.py`, `tests/live/RATE-01.py`, `tests/live/RATE-02.py`, `tests/support/performance.py` |

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| The last stopped service leaves no empty warning card or partial total | Switch between the current view and a second before it stopped | `tests/cases/RATE-02.py`, `tests/live/FIND-01.py` |
| Aliases, duplicate eligible keys, and repeated rows count each eligible service once; an eligible idle service produces `0` while no eligible readings stay `null` | Pass repeated service rows, multiple aliases, duplicate eligible keys, and idle vs unmatched eligible sets to `inference_totals` and snapshot projection | `tests/blood/inference/hub/series_tests.blood` (`an eligible service contributes once across aliases, repeated keys and repeated rows`, `no eligible rate stays unknown while an eligible idle service has measured zero`), `tests/cases/RATE-01.py` (`Performance.test_aliases_and_independent_runs`) |
| Overlapping `"service"` and numbered engine scopes, conflicting duplicate sources, counter resets, generation changes, sequence breaks, and counters above `9007199254740991` or out-of-range cache values yield `null` gaps without inflating sums or hiding disjoint valid readings | Submit overlapping scopes, disagreeing duplicate rows, counter drops, generation changes, sequence skips, and `2^53` or out-of-range cache values | `tests/blood/inference/hub/series_tests.blood` (`conflicting sources cannot inflate a confirmed contribution`, `matching duplicates collapse and overlapping engine and service scopes stay separate`, `a sequence gap or changed session invalidates rates independently of gauges`, `an invalid counter and out of range cache cannot mask a disjoint valid engine`), `tests/cases/RATE-01.py` (`Performance.test_engines_and_resets`, `Performance.test_overlap_and_conflicting_sources`) |
| First-token P95 requires 60 preceding contiguous source ticks, `>= 20` first tokens, compatible cumulative bucket increments, and a finite 95th-percentile bucket; failures withhold `p95_ms` without suppressing valid generation rates or eligible `first_count` | Replay 61+ source ticks with arrival jitter, 19 vs 20 arrivals, mid-window disruption with 60-tick recovery, `+Inf` percentiles, missing buckets, resets, and non-cumulative or conflicting duplicate buckets | `tests/blood/inference/hub/histogram_tests.blood` (`a non-cumulative increment invalidates the percentile even when both endpoint snapshots are valid`, `conflicting duplicate buckets or gauges leave independent counters available`), `tests/cases/RATE-01.py` (`Performance.test_latency_uses_source_ticks`, `Performance.test_histogram_failures_are_local`) |
| A finished-request average needs 60 contiguous seconds and restarts after a gap, a fall, a new generation, an unavailable second or a missing count; a quiet minute is a measured `0` | Replay 61 and 121 source ticks with a burst and with each interruption | `tests/blood/inference/hub/average_tests.blood`, `tests/cases/RATE-02.py` (`UnifiedNumbers.test_an_averaged_service_restarts_its_minute_on_a_new_run`) |
| An averaged service, a reading the engine never gives and an agent that never sends `running` leave speed and queue totals whole; a missing reading makes them partial | Combine live, slot-read, averaged and earlier-agent services | `tests/blood/inference/hub/unified_tests.blood`, `tests/cases/RATE-02.py` (`UnifiedNumbers.test_mixed_engines_share_names_units_totals_and_a_selected_second`, `UnifiedNumbers.test_a_missing_reading_differs_from_one_the_engine_never_gives`) |
| The browser panel displays live generation rates, queues, KV cache percentages, observation counts, `Insufficient data` below 20 first tokens, interpolated P95 at 20 first tokens, and `Unavailable` on counter reset for a multi-alias service | Run the live Chromium verification against the controlled local vLLM metrics stream in `tests/support/performance.py` | `tests/live/RATE-01.py` (`main`) |

## Surface

Inference has no entry point of its own; [Access](../access/README.md) lists `/` and `/assets/{file}`, [Registration](../registration/README.md) lists `/sparks/{agentId}` and `/api/v1/snapshot`, and [Overview](../overview/README.md) lists timeline selection and overview service-count coverage.

## Architectural decisions

- [Confirmed departure of a model service (ADR 0017)](../discovery/README.md#architectural-decisions)
- [Derive rates within a continuous service run](../../adr/0007-service-counter-identity.md)
- [Give every engine the same numbers and keep averages out of live speed](../../adr/0014-unified-engine-numbers.md)
- [Withhold unbounded percentiles, unsafe integer counters, overlapping scopes, and unverified totals](../../adr/0700-bounded-percentile-and-scope-withholding.md)

## Topics

- [Read service performance](performance.md): Per-engine rates, averages, requests in progress, queues, KV cache percentages, 60-second P95 latency interpolation, eligible cluster totals, and snapshot schema.
- [Inference browser panel](panel.md): Overview and Spark detail cards, engine names and never-reported readings, 900-slot SVG sparklines, stale warnings, insufficient-data labels, gap notices, and cluster totals visibility.
