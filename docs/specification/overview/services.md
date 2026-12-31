# Compare every model
[Overview](README.md) · [System specification](../README.md)

Read this for how the overview adds up the cluster figures, lists one row per model service and draws one speed line per service (`src/overview/page.blood`, `src/overview/assets/services.js`, `src/overview/assets/overview.css`). Readings and totals come from [service performance](../inference/performance.md), engine names and never-reported readings from [the inference panel](../inference/panel.md#engine-names-and-never-reported-readings), eligibility and workers from [worker matching](../membership/matching.md), cached points from [snapshot delivery](../history/snapshot.md), and the selected second from [the timeline](timeline.md).

## Page parts

`cluster_overview()` emits, inside `#monitor`, the figures (`[data-cluster]`), their note (`#coverage`), the chart group `<g id="service-lines">`, the `.services` table and `<template id="service-row">`, and loads `/assets/services.js` after `/assets/timeline.js`. `services.js` returns immediately when `window.cendele.timeline` is absent, which is the case while no Spark is registered. It renders on `cendele:history` and `cendele:selection`. Selecting a second or returning to live also redraws the lines and scale whenever the set of visible models changes.

## Lines and rows

1. A run is one `(endpoint, generation)` of one Spark. `services.js` keeps, for each run, 900 speeds indexed by `slot % 900`, and re-reads a history point only when its object changed. A run leaves when no retained second and no shown service holds it.
2. A line groups the runs of one Spark that share endpoint, engine kind (absent means `vllm`) and primary model name, the first name of the latest named report. A restart of the same model continues its line after a break; another model on the same endpoint gets its own line.
3. Every line has one row, ordered by Spark in roster order and then by endpoint. The order never depends on readings. A line stays while it has a current service or a run passing the [stop check](../inference/panel.md#render-cards-and-totals). A confirmed stop hides its row and line together. Selecting an earlier second restores both. A different model on the same endpoint leaves the retired line hidden.
4. The plotted speed is `average_tokens_per_second` when the service is `averaged` and `tokens_per_second` otherwise. Consecutive seconds join only when the generation, the plotted field and the engine scopes that supplied it are the same. Missing seconds stay empty. All lines share one axis from zero to `roundPeak` of the highest speed.
5. An averaged run also draws `.average-band`, a wide translucent band under its line, repeated in the row's line key and explained by `#average-legend`.

### Line styles

A line takes the lowest free style of 24 and keeps it while the page is open and the line is in the window. Style `n` uses hue `n % 8` and stroke pattern `(patterns[n % 8] + floor(n / 8)) % 3` (solid, dashed, dotted), so the first three lines differ in both hue and pattern. Lines without a free style are thin and neutral. Pointing at a row, tapping it or focusing one of its links sets `data-active` on the row and its line and fades the other lines; a neutral line turns to the text color.

The hues are the literals of `[data-hue]` in `overview.css`. They are chosen for the `--panel` surface: neighbouring styles differ by at least 8 under simulated deuteranopia and protanopia and by at least 15 in normal vision (OKLab distance times 100), each has at least 3:1 contrast, and any two hues with the same pattern among the first eight styles differ by at least 7 and 14. Repeat that check when a hue, a pattern or `--panel` changes.

## Readings of a row

| Column | Value |
|---|---|
| Model and engine | Every name of the service joined with ` · `, the engine name, the endpoint, and a note when it is excluded, absent or gives no readings, which points to the Spark page for the reason |
| Sparks | The serving Spark, then the workers of its match, each linked to Spark detail with the selected second. Workers of an `unresolved` match read `Possible worker`; those of a `dismissed` match are omitted |
| Speed | Sum over engine scopes, or the average with `One-minute average, not live` |
| In progress, Queue | Sum over engine scopes |
| First token · p95 | Highest `p95_ms` of the scopes with at least 20 first tokens |
| KV cache used | Highest `cache_pct` of the scopes |

- With several engine scopes, first token and KV cache read `Highest of N`, or `Highest of N of M` when some scopes have no value. A sum that lacks a scope reads `N of M engines`.
- `Not reported`: the engine kind never gives the reading. `Unavailable`: it should be there and is missing. `Insufficient data`: fewer than 20 first tokens, or less than one full minute of averaging. `0` is a measured zero.
- When the service is absent at the shown second, every reading is `—` if its Spark reported, `Offline` if the Spark is offline live, and `Gap` otherwise.
- A service without an `eligible` membership row is excluded. Its note is `Excluded from totals.` plus the reason: the match `basis`, `This address answers without saying which engine it runs.` for a refused identification, or `The service is not answering.` for another unavailable service. A live `reviewable` match adds a link to `/matches`.

## Cluster figures

`Live speed`, `In progress` and `Queue` are the only cluster figures. Live values come from `snapshot.inference.totals`. For a selected second they are sums over the eligible services of that second; the sum of `running` is withheld when an included service has `running: null` without being `partial`, because its agent predates the reading.

`#coverage` states `<n> of <m> services included` and, when it applies, how many are excluded, that totals are partial and why, how many averaged services live speed leaves out, how many engines give no queue, that an older agent does not send requests in progress, and how many services cannot be read because their Spark is silent. A figure without a value reads `Not reported` when no included engine gives it, `Unavailable` when it is missing, `—` when reporting Sparks run no model, and `Gap` when no Spark reported at the selected second.

## Limits

- `900` seconds per run, `24` distinct line styles, `8` services per Spark ([discovery](../discovery/models.md)).
- First token and KV cache have no cluster figure, because the highest or first value of one service does not describe the others.
- A style is assigned again when the page loads, so a line can change color after a reload if services appeared or left.
- Above 950 CSS pixels wide and 700 high the chart stays in view while the rows scroll. At 950 pixels and below each row becomes a card.

## Decisions

- [Remove a service from live views after 30 seconds of confirmed absence](../../adr/0017-confirm-service-departure.md)
- [Show every model service on the overview and the busiest port on each card](../../adr/0015-every-model-on-the-overview.md)
- [Keep one selected second across the dashboard](../../adr/0008-shared-selection.md)
- [Give every engine the same numbers and keep averages out of live speed](../../adr/0014-unified-engine-numbers.md)
