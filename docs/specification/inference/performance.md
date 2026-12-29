# Read service performance
[Inference](README.md) · [System specification](../README.md)

Read this for how the Hub derives per-engine and per-service generation rates, waiting queues, KV cache occupancy, 60-second first-token P95 latency estimates, eligible cluster totals, and the inference snapshot schema (`src/inference/series.blood`, `src/inference/histogram.blood`, `src/inference/feature.json`). Input `ServiceEvidence` and `Engine` counters come from [local models and metrics](../discovery/models.md), source history retention belongs to [the observation window](../history/window.md), and eligible service keys come from [worker corroboration and matching](../membership/matching.md).

## Derive service readings

`src/inference/feature.json` binds `record_inference(id, sample, mut fields)` to the [derivation hook](../registration/contracts.md#hub-extension-hooks). History has assigned the display slot when this hook runs. Inference reads `history_source(id)` in arrival order before History appends `sample` or strips `engine.buckets` from the plotted observation. Slot order has no role in counter continuity.

1. When `sample.services` is empty, `record_inference` appends `"inference":[]` to the point JSON. Otherwise it calls `inference_services(id, sample, history_source(id))` and encodes the returned `Vec<InferenceService>`.
2. `inference_services` deduplicates `sample.services` by `"${service.endpoint}|${service.generation}"` in first-seen order and collects each unique `engine.scope` across rows sharing that `(endpoint, generation)`.
3. For each scope, `inference_reading` calls `inference_source(sample, service, scope)`, which scans every `ServiceEvidence` in `sample.services` with `source.endpoint == service.endpoint`:
   - If any matching entry has `source.available == false` or `source.generation != service.generation`, `inference_source` returns `.None`.
   - When multiple matching entries report the same `scope`, identical duplicates collapse into one `Engine`. Any field that disagrees across duplicates is cleared individually (`tokens`, `waiting`, `cache`, or `first_count` set to `.None`, or `buckets` cleared when `same_inference_buckets` returns `false`), leaving non-conflicting fields intact.
4. When a service row reports `available == false` with an empty `engines` vector, `inference_services` emits an `InferenceService` with `engines: []`, `tokens_per_second: null`, `waiting: null`, and `partial: true`. When `available == false` with non-empty `engines`, `inference_source` returns `.None`, leaving every `InferenceEngine` metric `null` and `partial: true`.
5. `inference_rate` computes `tokens_per_second` as `current - before` against `previous = history[history.len() - 1]` only when `history` is non-empty, `inference_contiguous(previous, sample, 1)` holds (`earlier.generation == later.generation && earlier.tick + 1 == later.tick && earlier.sequence + 1 == later.sequence`), both `tokens` counters pass `inference_count` (`<= 9007199254740991`), and `current >= before`. First observations, counter reversals, session changes, sequence or tick skips, and unavailable previous sources yield `null`.
6. `inference_reading` sets `waiting` via `inference_count(engine.waiting)` and computes `cache_pct = fraction * 100.0` only when `engine.cache` is within `0.0..=1.0` (out-of-range or non-finite values yield `null`).
7. `inference_service_sum` accumulates per-engine `tokens_per_second` and `waiting` via `inference_add` into the parent `InferenceService`:
   - When both `scope == "service"` and at least one non-`"service"` engine scope have valid rates, `row.tokens_per_second` is withheld as `null` while each engine keeps its own rate. The same overlap check applies independently to `row.waiting`.
   - If any engine lacks `tokens_per_second` or `waiting`, if `inference_add` overflows `9007199254740991` (setting `sum.invalid = true` and clearing the sum to `null`), if either sum is withheld for scope overlap, or if `row.engines` is empty, `row.partial` is set to `true`.

## Estimate one-minute first-token latency

`inference_reading` delegates first-token latency derivation to `inference_latency` in `src/inference/histogram.blood`.

1. `inference_latency` requires `history.len() == 60` (60 preceding observations plus `sample`, forming 61 consecutive source ticks) and a valid `inference_count(engine.first_count)` on `sample`.
2. Stepping backward for `offset` in `1..=60` over `previous = history[60 - offset]`, it verifies `inference_contiguous(previous, sample, offset)`, resolves `earlier = inference_source(previous, service, engine.scope)`, checks `inference_count(earlier.first_count)`, and rejects any counter drop where `earlier.first_count > next.first_count`. Any failure exits immediately, leaving both `first_count` and `p95_ms` as `null`.
3. On each adjacent tick pair `(earlier, next)`, `inference_latency` tracks `compatible = compatible && compatible_buckets(earlier, next)` without aborting on incompatibility. `compatible_buckets` requires:
   - `.Some` `first_count` on both `earlier` and `next`;
   - `buckets.len() >= 2` with identical lengths and matching `upper_seconds` at every index;
   - strictly increasing finite positive `upper_seconds` starting above `0.0`, ending with a single `.None` (`+Inf`) bucket whose counts equal `earlier.first_count` and `next.first_count`;
   - non-decreasing cumulative bucket counts on `earlier`, non-decreasing counts from `earlier` to `next`, and non-decreasing per-tick increments `end.count - start.count` across buckets.
4. At `offset == 60`, `inference_latency` always publishes `reading.first_count = .Some(total - count)`. Publishing `first_count` does not require `compatible_buckets`.
5. Only when `compatible` remains `true` across all 60 transitions does `inference_latency` call `inference_percentile(earlier, engine, total - count)`. `inference_percentile` requires `count >= 20`, sets `rank = 95 * count`, walks cumulative bucket deltas `bucket.count - earlier.buckets[i].count` from `lower = 0.0` (`below = 0`), finds the first finite bucket where `cumulative * 100 >= rank`, and linearly interpolates `ms = (lower + (upper - lower) * ((rank - below * 100) / ((cumulative - below) * 100))) * 1000.0`. If the rank reaches the `.None` (`+Inf`) bucket or produces a non-finite millisecond result, `p95_ms` is withheld as `null`.
6. Histogram or window failures affect only `first_count` and `p95_ms`; valid `tokens_per_second`, `waiting`, and `cache_pct` remain populated.

## Project snapshot and cluster totals

`src/inference/feature.json` binds `project_inference(roster, now_ms, mut fields)` to the `project_history` hook.

1. For each agent in `roster.agents`, `project_inference` skips entries where `agent.latest` is absent, `latest.services` is empty, or `contact_age(contact(agent.id), now_ms)` is absent or `>= 1000 ms`.
2. For each live agent (`contact_age < 1000 ms`), it computes `slot = std.num.min(timeline.anchor_ms, now_ms) / 1000`, decodes `InferencePoint` from `history_point(agent.id, slot)`, and appends every `InferenceService` to `InferenceSnapshot.services`.
3. It calls `history_eligible(now_ms, mut ids)`. Only when `ids` is non-empty and `ids[0] == "@membership"` does it compute `InferenceSnapshot.totals = .Some(inference_totals(view.services, ids.slice(1, ids.len())))`; without `"@membership"`, `inference.totals` is JSON `null`.
4. `inference_totals` keys each service by `"${service.id}|${service.endpoint}|${service.generation}"`:
   - Services absent from `eligible` set `partial = true` and are skipped.
   - Repeated identical keys after the first match are ignored.
   - If `inference_conflict` finds any other row in `services` with the same `(id, endpoint)` and a differing `generation`, `tokens_per_second`, `waiting`, or `partial`, the conflicting service is excluded and `partial` becomes `true`.
   - Eligible non-conflicting `tokens_per_second` and `waiting` values accumulate via `inference_add`. Any eligible service with `partial == true` or a `null` rate or queue, any `eligible` key missing from `services`, any sum overflow above `9007199254740991`, or an empty `included` set forces `partial = true`.
   - When `included` is empty, both `tokens_per_second` and `waiting` stay `null` (`partial: true`), distinct from an eligible idle service reporting `0`.

## Snapshot schema

- `InferencePoint` (embedded in each history point): `inference: Vec<InferenceService>`.
- `InferenceSnapshot` (top-level `snapshot.inference`): `services: Vec<InferenceService>`, `totals: Option<InferenceTotals>` (`null` without `"@membership"`).
- `InferenceService`: `id`, `endpoint`, `generation`, `tokens_per_second`, `waiting`, `partial`, `engines: Vec<InferenceEngine>`.
- `InferenceEngine`: `scope`, `tokens_per_second`, `waiting`, `cache_pct`, `first_count`, `p95_ms`.
- `InferenceTotals`: `tokens_per_second`, `waiting`, `partial`.
- Every absent `Option` field serializes as JSON `null`.

## Limits

- `9007199254740991` (`2^53 - 1`): maximum accepted integer in `inference_count` (`tokens`, `waiting`, `first_count`) and in `inference_add`; sum overflow invalidates the entire accumulated sum to `null` and marks `partial = true`.
- `0.0..=1.0`: accepted range for `engine.cache`; out-of-range or non-finite values yield `cache_pct: null`.
- `60` preceding contiguous observations (`61` consecutive source ticks verified by `inference_contiguous`): required window for `first_count` and `p95_ms`.
- `buckets.len() >= 2`: minimum histogram bucket count (at least one finite positive upper bound plus the trailing `.None` `+Inf` bucket).
- `first_count >= 20`: minimum one-minute observation count required for `inference_percentile`.
- `contact_age < 1000 ms`: live cutoff for including an agent's services in `snapshot.inference.services`.
- `min(timeline.anchor_ms, now_ms) / 1000`: slot lookup formula for reading each live agent's `InferencePoint` from `history_point`.
- `"@membership"` at `ids[0]` of `history_eligible`: required sentinel for non-null `snapshot.inference.totals`.

## Decisions

- [Derive rates within a continuous service run](../../adr/0007-service-counter-identity.md)
- [Withhold unbounded percentiles, unsafe integer counters, overlapping scopes, and unverified totals](../../adr/0700-bounded-percentile-and-scope-withholding.md)
