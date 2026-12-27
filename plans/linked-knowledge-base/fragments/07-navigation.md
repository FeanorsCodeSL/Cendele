# Inference navigation fragment

Shared index and map updates required for `inference` during T12 consolidation.

## `docs/adr/README.md`

Under `## Inference`:

- `[Derive rates within a continuous service run](0007-service-counter-identity.md)`
- `[Withhold unbounded percentiles, unsafe integer counters, overlapping scopes, and unverified totals](0700-bounded-percentile-and-scope-withholding.md)`

## `docs/REPO_NAVIGATION_MAP.md`

Replace the `Inference` row with:

| Task | Guide | Source | Tests |
|---|---|---|---|
| Read generation, queue, cache and latency | [Inference](specification/inference/README.md) | `src/inference/**` | `tests/blood/inference/hub/*.blood`, `tests/cases/RATE-01.py`, `tests/live/RATE-01.py` |

## `docs/specification/README.md`

Replace the `Inference` row under `## Capabilities` with:

| Capability | Owns |
|---|---|
| [Inference](inference/README.md) | Per-engine throughput, queue depth, KV cache occupancy, 60-second first-token P95 latency estimation, eligible cluster totals, and browser performance cards |

Under `## Journeys`, step 3 already links `[inference rates](inference/performance.md)` and needs no change.

## Checked maps requiring no inference changes

- `docs/specification/stories.md`: `[Inference](inference/stories/performance.md)` with `RATE-01` is already accurate.
- `docs/specification/implementation.md`: `` `src/inference/**` `` mapped to `[Inference](inference/README.md)` is already accurate.
- `docs/DOCUMENTATION_GOVERNANCE.md`: existing review triggers and ownership rows already cover `inference`.
- `docs/specification/references.md`: no inference-specific external references need adding.
