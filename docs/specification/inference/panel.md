# Inference browser panel
[Inference](README.md) · [System specification](../README.md)

Read this for how the Hub renders the inference panel shell and how the browser displays per-service and per-engine cards, 900-slot SVG sparklines, engine names, never-reported readings, per-metric stale warnings, insufficient-data and gap states, and cluster totals (`src/inference/panel.blood`, `src/inference/assets/inference.js`, `src/inference/assets/inference.css`). Derived metrics come from [service performance](performance.md), shared formatting and polling come from [shared browser contracts](../registration/contracts.md), cached history points come from [snapshot delivery](../history/snapshot.md), and freshness keys come from [contact and sensor freshness](../history/freshness.md).

## Server-rendered shell

`src/inference/feature.json` binds `inference_panel("")` to `overview_panels` (rendered on `/`) and `inference_panel(id)` to `detail_panels` (rendered on `/sparks/{agentId}`).

1. `inference_panel` in `src/inference/panel.blood` emits `<section data-inference="<escaped id>" hidden>` containing `<link rel="stylesheet" href="/assets/inference.css">`, `<h2>Model performance</h2>`, `<p data-inference-totals hidden>`, `<div data-inference-rows>`, `<template id="inference-service">`, `<template id="inference-engine">`, and `<script src="/assets/inference.js" defer></script>`.
2. `inference_indicator` generates six `<dl>` metric rows inside `#inference-engine`: `rate` (`Generation`), `average` (`Averaged speed · 1 min`), `running` (`In progress`), `waiting` (`Queue`), `cache` (`KV cache used`), and `p95` (`First token · p95 · 1 min`, with `<span data-first-count>` inside the second `<dd>`).
3. Each indicator embeds `<svg viewBox="0 0 900 60" preserveAspectRatio="none" role="img">` with `.inference-grid` (`M0 56H900 M300 4V56 M600 4V56`), `.inference-trend`, and `.inference-selection` paths.

## Engine names and never-reported readings

`src/inference/assets/inference.js` is the only browser home of engine names and of the readings an engine kind never gives. It assigns two functions to `window.cendele` on `/` and `/sparks/{agentId}`; other scripts call them while rendering, after `inference.js` has run.

- `window.cendele.engineLabel(kind)` returns `vLLM`, `SGLang`, `TensorFold`, `llama.cpp`, `Ollama`, `TensorRT-LLM`, `NIM (vLLM)` or `NIM (SGLang)`. `null` or `undefined` gives `vLLM`; any other value gives `Unknown engine`. `window.cendele.engineKind(source)` returns the `kind` of a `ServiceEvidence`, `unidentified` for one with `limited: "denied"` and no `kind`, and `null` otherwise, so callers pass its result to `engineLabel` and never name a refused address `vLLM`.
- `window.cendele.reported(kind, field, averaged = false)` returns `false` when the engine kind never gives `field`, a name of `InferenceEngine` ([Snapshot schema](performance.md#snapshot-schema)). A `null` value is shown as `Not reported` when it returns `false` and as `Unavailable` when it returns `true`.

| Kind | Fields for which `reported` is `false` |
|---|---|
| `llamacpp` | `waiting`, `cache_pct`, `first_count`, `p95_ms`, `average_tokens_per_second` |
| `ollama` read through its runners | `waiting`, `cache_pct`, `first_count`, `p95_ms` |
| `ollama` with `averaged` | `tokens_per_second`, `cache_pct` |
| `trtllm` | `tokens_per_second` |
| every other kind | `average_tokens_per_second` |

Pass the `averaged` value of the service or engine: Ollama gives a queue and first tokens only through its `/metrics`, which counts finished requests, and an averaged reading of any kind has no live speed.

## Render cards and totals

`src/inference/assets/inference.js` subscribes to `cendele:history` and `cendele:selection` on `document` and runs `render()` on load.

1. If `window.cendele.snapshot.inference` or `window.cendele.history` is absent, `render()` returns without updating the DOM.
2. `render()` sets `live = history.selected == null` and reads `spark = panel.dataset.inference`. On the overview (`spark === ""`), it iterates every agent in `snapshot.agents`; on a Spark detail page (`spark !== ""`), it includes only the agent where `agent.id === spark`.
3. In live mode, each agent reads `snapshot.inference.services` filtered by `row.id === agent.id`, resolves display names from `agent.latest`, and passes `agent.freshness` to `engineCard`. In selected mode, it reads `point = history.point(agent.id, history.selected)`, reads `point.inference` and `point.observation`, and passes `{}` for freshness so live stale warnings stay hidden on historical slots.
4. When an agent has no current `services`, `render()` shows a fallback only for a retained service that passes `window.cendele.retainedRuns`. A missing report (`agent.age_ms >= 1000` live or `!point` when selected) gives `<Agent> · Gap`. A report without service readings gives `<Agent> · No service readings`.
5. For each `InferenceService`, `serviceCard` clones `#inference-service`, sets `data-inference-service` to `service.endpoint`, joins matching `observation.services` `names` with ` · ` (defaulting to `Model name unavailable`), and sets `[data-inference-source]` to `<Agent> · <engine name> · <endpoint> · Last 15 min`, omitting the engine name when no observed service matches.
6. `[data-inference-summary]` renders `Total · <speed> · <in progress> · <waiting>` or `Partial total · …` (toggling `data-partial` on `service.partial`) when `service.engines.length > 1`. The speed of an averaged service reads `<rate> averaged over 1 min`, or `Averaged speed needs one full minute`. When `service.engines` is empty it renders `No readings` for an available service and `Service unavailable` otherwise, and hides itself when `service.engines.length === 1`.
7. For each `InferenceEngine`, `engineCard` clones `#inference-engine`, sets `data-engine` to `engine.scope`, and titles `<h4>` as `Service` when `scope === "service"` or `Engine <scope>` otherwise.
8. Each metric looks up `freshness["service/<endpoint>/<generation>/<scope>/<metric>"]` for `tokens`, `completed`, `running`, `waiting`, `cache`, and `buckets`. When `age >= 3000` ms, the cell sets `data-warning` and displays `Stale · <Math.floor(age / 1000)> s`; otherwise it clears `data-warning` and renders the value. `<missing>` below is `Not reported` or `Unavailable` according to `reported(kind, field)`:
   - `rate` (`tokens`): `window.cendele.seriesValue("tokens_per_second", engine.tokens_per_second)`, `Not reported` when `engine.averaged`, or `<missing>` when null.
   - `average` (`completed`): `window.cendele.seriesValue("average", engine.average_tokens_per_second)`, `Insufficient data` when `engine.averaged` and the average is null, or `<missing>`. The row is hidden unless `engine.averaged` is `true` or the kind never gives live speed.
   - `running` (`running`): `window.cendele.seriesValue("running", engine.running)`, or `<missing>` when null.
   - `waiting` (`waiting`): `<count> waiting` when non-null, or `<missing>` when null.
   - `cache` (`cache`): `window.cendele.seriesValue("cache_pct", engine.cache_pct).replace(" %", "%")`, or `<missing>` when null.
   - `p95` (`buckets`): `Not reported` when the kind never gives it; `Insufficient data` when `first_count == null || first_count < 20`; otherwise `window.cendele.seriesValue("first_token_ms", engine.p95_ms)`, which displays `Unavailable` when `first_count >= 20` and `p95_ms == null`.
   - `[data-first-count]`: empty when the kind never gives `p95_ms`, `Count unavailable` when `first_count == null`, `1 first token` when `first_count === 1`, or `<count> first tokens` otherwise.
9. The live overview shows totals only with current services and non-null `snapshot.inference.totals`. `clusterSummary()` renders `Total` or `Partial total` from `totals`, toggles `data-partial` on `totals.partial`, and appends `<N> averaged service(s) left out of speed` when `totals.averaged` is above zero. A null speed or queue reads `unavailable` in a partial total and `not reported` in a whole one. A null `running` reads `In progress unavailable`, and an absent one is omitted.
10. `render()` replaces `[data-inference-rows]` with the built nodes and hides `[data-inference]` when no cards or fallback notices exist.

`window.cendele.retainedRuns(agent, points)` supplies the same check to fallback notices and [overview lines](../overview/services.md#lines-and-rows). For each endpoint with a [stop marker](../registration/contracts.md#shared-wire-structs) in this Spark's window, it keeps the latest reported generation and generations with available readings after the most recent stop through the selected second. This removes a temporary startup warning once the first successful reading starts its own generation. Live mode includes `agent.latest` while history pages arrive. A gap or a later omission leaves the stop in force. Endpoints without a marker keep the full window. No operation removes stored points.

## Draw 15-minute sparklines

1. `engineCard` collects `{slot, engine}` pairs from `history.points(agent.id)` matching `(endpoint, generation)` and `scope`, and calls `chart()` on the six `<svg>` elements in order: `tokens_per_second`, `average_tokens_per_second`, `running`, `waiting`, `cache_pct`, and `p95_ms`.
2. `chart()` initializes `peak` to `100` for `cache_pct` and `1` for all other fields, then expands `peak` to the maximum finite reading for that engine in the retained window.
3. Each finite reading maps to `x = 899 + slot - snapshot.now` and `y = Math.round(56 - 52 * (value / peak))` inside `viewBox="0 0 900 60"`. Consecutive slots (`previous + 1 === slot`) draw `L` segments; non-consecutive or isolated slots begin a new `M x y h0.1` subpath so gaps break the trace and single-second points remain visible.
4. `.inference-selection` draws `M<899 + history.selected - snapshot.now> 0V60` when a slot is selected and clears `d` when live.
5. `src/inference/assets/inference.css` formats metrics with `font-variant-numeric: tabular-nums`, lays out `<dl>` indicators in an auto-fit grid (`minmax(min(100%, 13rem), 1fr)`), strokes `.inference-trend` in `var(--gold)` (`var(--latency)` for `[data-p95] + dd .inference-trend`), highlights `[data-partial]` and `[data-warning]` in `var(--warn)`, and dims text under `[data-connection="disconnected"] [data-inference]`.

## Limits

- `900` horizontal SVG slots (`x = 899 + slot - snapshot.now` in `viewBox="0 0 900 60"`), aligned to the 900-second Hub window.
- `>= 3000 ms` per-metric freshness age displays `Stale · N s` with `data-warning` in live mode only; selected historical slots pass an empty freshness map.
- `first_count == null || first_count < 20` renders `Insufficient data` for `p95`, while `first_count >= 20` with `p95_ms == null` renders `Unavailable`; the wire schema and panel do not differentiate specific unavailability causes.
- `[data-inference-totals]` stays hidden on Spark detail pages, during historical selection, without current services, and whenever `snapshot.inference.totals` is `null`.
- `[data-inference]` stays hidden when no filtered agent has current services or visible retained runs.

## Decisions

- [Remove a service from live views after 30 seconds of confirmed absence](../../adr/0017-confirm-service-departure.md)
- [Derive rates within a continuous service run](../../adr/0007-service-counter-identity.md)
- [Give every engine the same numbers and keep averages out of live speed](../../adr/0014-unified-engine-numbers.md)
