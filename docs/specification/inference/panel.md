# Inference browser panel
[Inference](README.md) · [System specification](../README.md)

Read this for how the Hub renders the inference panel shell and how the browser displays per-service and per-engine cards, 900-slot SVG sparklines, per-metric stale warnings, insufficient-data and gap states, and cluster totals (`src/inference/panel.blood`, `src/inference/assets/inference.js`, `src/inference/assets/inference.css`). Derived metrics come from [service performance](performance.md), shared formatting and polling come from [shared browser contracts](../registration/contracts.md), cached history points come from [snapshot delivery](../history/snapshot.md), and freshness keys come from [contact and sensor freshness](../history/freshness.md).

## Server-rendered shell

`src/inference/feature.json` binds `inference_panel("")` to `overview_panels` (rendered on `/`) and `inference_panel(id)` to `detail_panels` (rendered on `/sparks/{agentId}`).

1. `inference_panel` in `src/inference/panel.blood` emits `<section data-inference="<escaped id>" hidden>` containing `<link rel="stylesheet" href="/assets/inference.css">`, `<h2>Model performance</h2>`, `<p data-inference-totals hidden>`, `<div data-inference-rows>`, `<template id="inference-service">`, `<template id="inference-engine">`, and `<script src="/assets/inference.js" defer></script>`.
2. `inference_indicator` generates four `<dl>` metric rows inside `#inference-engine`: `rate` (`Generation`), `waiting` (`Queue`), `cache` (`KV cache used`), and `p95` (`First token · p95 · 1 min`, with `<span data-first-count>` inside the second `<dd>`).
3. Each indicator embeds `<svg viewBox="0 0 900 60" preserveAspectRatio="none" role="img">` with `.inference-grid` (`M0 56H900 M300 4V56 M600 4V56`), `.inference-trend`, and `.inference-selection` paths.

## Render cards and totals

`src/inference/assets/inference.js` subscribes to `cendele:history` and `cendele:selection` on `document` and runs `render()` on load.

1. If `window.cendele.snapshot.inference` or `window.cendele.history` is absent, `render()` returns without updating the DOM.
2. `render()` sets `live = history.selected == null` and reads `spark = panel.dataset.inference`. On the overview (`spark === ""`), it iterates every agent in `snapshot.agents`; on a Spark detail page (`spark !== ""`), it includes only the agent where `agent.id === spark`.
3. In live mode, each agent reads `snapshot.inference.services` filtered by `row.id === agent.id`, resolves display names from `agent.latest`, and passes `agent.freshness` to `engineCard`. In selected mode, it reads `point = history.point(agent.id, history.selected)`, reads `point.inference` and `point.observation`, and passes `{}` for freshness so live stale warnings stay hidden on historical slots.
4. When an agent has no current `services` but `history.points(agent.id)` contains at least one point with non-empty `inference`, `render()` appends a fallback `<p>` element: `<Agent> · Gap` when `missing` is true (`agent.age_ms >= 1000` in live mode, or `!point` in selected mode), or `<Agent> · No service readings` when the report is present without service readings.
5. For each `InferenceService`, `serviceCard` clones `#inference-service`, sets `data-inference-service` to `service.endpoint`, joins matching `observation.services` `names` with ` · ` (defaulting to `Model name unavailable`), and sets `[data-inference-source]` to `<Agent> · <endpoint> · Last 15 min`.
6. `[data-inference-summary]` renders `Total · <rate> · <waiting>` or `Partial total · <rate> · <waiting>` (toggling `data-partial` on `service.partial`) when `service.engines.length > 1`, renders `Service unavailable` when `service.engines` is empty, and hides itself when `service.engines.length === 1`.
7. For each `InferenceEngine`, `engineCard` clones `#inference-engine`, sets `data-engine` to `engine.scope`, and titles `<h4>` as `Service` when `scope === "service"` or `Engine <scope>` otherwise.
8. Each metric looks up `freshness["service/<endpoint>/<generation>/<scope>/<metric>"]` for `tokens`, `waiting`, `cache`, and `buckets`. When `age >= 3000` ms, the cell sets `data-warning` and displays `Stale · <Math.floor(age / 1000)> s`; otherwise it clears `data-warning` and renders the value:
   - `rate` (`tokens`): `window.cendele.seriesValue("tokens_per_second", engine.tokens_per_second)` (`Unavailable` when null).
   - `waiting` (`waiting`): `<count> waiting` when non-null, or `Unavailable` when null.
   - `cache` (`cache`): `window.cendele.seriesValue("cache_pct", engine.cache_pct).replace(" %", "%")` (`Unavailable` when null).
   - `p95` (`buckets`): `Insufficient data` when `first_count == null || first_count < 20`; otherwise `window.cendele.seriesValue("first_token_ms", engine.p95_ms)`, which displays `Unavailable` when `first_count >= 20` and `p95_ms == null`.
   - `[data-first-count]`: `Count unavailable` when `first_count == null`, `1 first token` when `first_count === 1`, or `<count> first tokens` otherwise.
9. `render()` sets `totals.hidden = !live || !!spark || snapshot.inference.totals == null`. When visible (live overview with non-null `totals`), `summary()` renders `Total · <rate> · <waiting>` or `Partial total · <rate> · <waiting>` and toggles `data-partial` on `totals.partial`.
10. `render()` replaces `[data-inference-rows]` with the built nodes and hides `[data-inference]` when no cards or fallback notices exist.

## Draw 15-minute sparklines

1. `engineCard` collects `{slot, engine}` pairs from `history.points(agent.id)` matching `(endpoint, generation)` and `scope`, and calls `chart()` on the four `<svg>` elements in order: `tokens_per_second`, `waiting`, `cache_pct`, and `p95_ms`.
2. `chart()` initializes `peak` to `100` for `cache_pct` and `1` for all other fields, then expands `peak` to the maximum finite reading for that engine in the retained window.
3. Each finite reading maps to `x = 899 + slot - snapshot.now` and `y = Math.round(56 - 52 * (value / peak))` inside `viewBox="0 0 900 60"`. Consecutive slots (`previous + 1 === slot`) draw `L` segments; non-consecutive or isolated slots begin a new `M x y h0.1` subpath so gaps break the trace and single-second points remain visible.
4. `.inference-selection` draws `M<899 + history.selected - snapshot.now> 0V60` when a slot is selected and clears `d` when live.
5. `src/inference/assets/inference.css` formats metrics with `font-variant-numeric: tabular-nums`, lays out `<dl>` indicators in an auto-fit grid (`minmax(min(100%, 13rem), 1fr)`), strokes `.inference-trend` in `var(--gold)` (`var(--latency)` for `[data-p95] + dd .inference-trend`), highlights `[data-partial]` and `[data-warning]` in `var(--warn)`, and dims text under `[data-connection="disconnected"] [data-inference]`.

## Limits

- `900` horizontal SVG slots (`x = 899 + slot - snapshot.now` in `viewBox="0 0 900 60"`), aligned to the 900-second Hub window.
- `>= 3000 ms` per-metric freshness age displays `Stale · N s` with `data-warning` in live mode only; selected historical slots pass an empty freshness map.
- `first_count == null || first_count < 20` renders `Insufficient data` for `p95`, while `first_count >= 20` with `p95_ms == null` renders `Unavailable`; the wire schema and panel do not differentiate specific unavailability causes.
- `[data-inference-totals]` stays hidden on Spark detail pages, during historical selection, and whenever `snapshot.inference.totals` is `null`.
- `[data-inference]` stays hidden when no filtered agent has current services or retained inference points.

## Decision

[Derive rates within a continuous service run](../../adr/0007-service-counter-identity.md)
