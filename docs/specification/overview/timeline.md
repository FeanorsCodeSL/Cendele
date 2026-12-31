# Compare a selected second
[Overview](README.md) · [System specification](../README.md)

Read this topic for how Cendelë composes and updates the synchronized 15-minute timeline across the overview and Spark detail pages, propagates `?at=BOOT.SLOT` selection, plots traces and summaries, adapts across screen widths, and presents expiry or browser disconnection.

## Page composition and visibility

`src/overview/feature.json` requires `history`, `discovery`, `hardware`, `inference`, and `membership`, registering `cluster_overview()` (`src/overview/page.blood`) on `overview_panels` (`GET /`) and `spark_timeline()` (`src/overview/details.blood`) on `detail_panels` (`GET /sparks/{agentId}`). Both functions emit `<link rel="stylesheet" href="/assets/overview.css">`, `<script defer src="/assets/timeline.js"></script>`, and `<section id="monitor" hidden>`.

On load, `src/overview/assets/timeline.js` indexes every `.spark-card[data-agent]` into a map and sets detail mode when `.spark-grid` is absent. When zero Sparks exist (`!cards.size`), the script returns immediately and leaves `#monitor` hidden so the empty-cluster shell renders unchanged. When at least one Spark exists, `timeline.js` moves `main h1` into `.cluster-title`, moves `.add-spark` before `.mast form` on the overview, appends a `.marker` SVG `<path>` to each `.memory-history svg`, inserts `#monitor` ahead of `.spark-grid` (overview) or the single `.spark-card` (detail), and sets `timeline.hidden = false`.

- On the overview, `composeCard()` clones `<template id="spark-summary">`, places the Spark heading and `.history-status` in `.spark-heading`, adds `<svg class="gpu-trend">` (`role="img"`, `aria-label="GPU activity over the last 15 minutes, from 0 to 100 percent"`), moves the memory label and `[data-memory]` into `.available`, inserts `.hardware` after `.available`, and moves `.memory-history`, the hardware `h3`, and `[data-network]` inside `<details class="hardware"><summary>Memory history &amp; network</summary></details>`.
- On Spark detail, `composeCard()` clones `<template id="spark-readings">`, replaces the memory label with `<h2>Available memory</h2>` alongside `[data-memory]` in `.reading-head`, moves `.history-status` into `.cluster-head`, and places `.memory-history` before `.hardware`.

## Select and compare a second

1. `timeline.js` derives local clock labels from the fixed-boot Hub wall mapping `(state.snapshot.wall + slot - state.snapshot.now) * 1000` ([Observation window and contact state](../history/window.md)) using `Intl.DateTimeFormat("en-GB", {hour: "2-digit", minute: "2-digit", second: "2-digit"})` (`HH:MM:SS`). `updateTicks()` runs on draw and `window` `resize`, formatting the `.ticks span` elements visible at the last resize (`getClientRects().length > 0`) as `HH:MM` (`displayTime(slot).slice(0, 5)`) evenly spaced across `[oldest, now]`.
2. While `window.cendele.connected` is `true`, interactive controls select an exact Hub observation slot through `window.cendele.history.select(slot)` ([Snapshot pagination and browser cache](../history/snapshot.md)):
   - `#timeline` (`<input type="range" min="0" max="899" step="1">`, `aria-label="Select a second"`, `aria-describedby="plot-hint"`) updates `min = oldest`, `max = now`, `value = slot`, and `aria-valuetext = #view-time`. Dragging or pressing arrow/page/Home keys fires `input`; clicking `#timeline` or pressing `End` while live (`history.selected === null`) pins the current slot.
   - `#earlier` (`aria-label="One second earlier"`) and `#later` (`aria-label="One second later"`) step by `-1` and `+1` second and disable when disconnected or at `slot <= oldest` and `slot >= now` respectively.
   - `#view-time` displays `<State> · HH:MM:SS`, where `<State>` is `Live` (`data-live="true"`), `Selected` (`data-live="false"`), or `Hub disconnected` (`data-live="false"`), or `"Hub disconnected"` without a timestamp when disconnected before the first snapshot arrives.
3. `syncLinks()` builds `?at=BOOT.SLOT` (`"?at=" + state.snapshot.boot + "." + selected`, or `""` when live), rewrites `href` on every `.spark-card a`, `.spark-detail > a[href="/"]`, and `.mast a[href="/"]`, and updates the browser URL via `window.history.replaceState`.
4. Clicking `#back-live` (hidden while live or disconnected) calls `select(null)`, removes `?at=`, resumes live rendering, and returns keyboard focus to `#timeline` with `range.focus({preventScroll: true})`.

## Hardware traces and card summaries

[Compare every model](services.md) owns the cluster figures, the model rows and the speed lines of the overview chart. `timeline.js` owns the time axis and everything about hardware, and assigns `window.cendele.timeline` for `services.js`: `position(slot)`, `roundPeak(max)`, `labelScale(scale, peak)` and `selectionQuery()`.

- **Reporting and coverage:** `#reporting` displays `"<fresh> of <total> reporting now"` for online Sparks with `age_ms < 1000`, adding `.warning` when `fresh !== total`. On Spark detail, `#coverage` shows `"Gap · No report at this second"` (`.warning`) when `history.point(detail, selected)` is `null`, or `"Memory stalls show the last 10 seconds."` otherwise.
- **SVG traces, scaling, and markers:** Both main plots (`cluster_overview` and `spark_timeline`) and overview `.gpu-trend` use `viewBox="0 0 899 160"`. `position(slot)` maps `[oldest, now]` across `0..899` (returning `899` when `now === oldest`). `trace()` draws `gpu_pct` and `memory_stall_pct`, skips non-finite points and joins adjacent segments with `L` only when `previous.slot + 1 === point.slot` and both points have the same `observation.generation`; any gap or session change starts a new subpath (`M x y h0.01`).
  - Y-axis peaks use fixed `100` for `gpu_pct` and `roundPeak(max)` otherwise (rounding up to a multiple of `10^floor(log10(max)) / 5`, floor `0.02`, or `1` when no positive value exists) formatted with compact `Intl.NumberFormat` (`maximumFractionDigits: 2`). When no trace has points, `#plot-state` shows `"No speed readings in this window"` on overview or `"No hardware readings in this window"` on Spark detail. When a slot is selected, `render()` writes `"M" + (899 + selected - snapshot.now) + " 0V96"` to `.memory-history svg .marker` (matching `history.js`'s fixed 900-second axis and `viewBox="0 0 900 96"`), writes `"M" + position(selected) + " 0V160"` to `#monitor` and `.gpu-trend` `.marker` paths, and clears `d` when live.
- **Collapsed Spark cards and busiest-port summary:** On the overview, `showReadings()` reads `agent.latest` while live (`offline = agent.status === "offline"`, `awaiting = agent.status === "awaiting"`, `gap = !offline && !awaiting && agent.age_ms >= 1000`) or `history.point(agent.id, selected)?.observation` while selected (`gap = !sample`), toggling `.gap` on `.spark-card` (`offline || gap`) and `.missing` on `[data-hardware-field^="gpu_"]`. Full sensor and per-port formatting belongs to [Network port rates and display](../hardware/network.md). For `.port-summary`, `timeline.js` chooses the single port from `sample.measurements.network` maximizing `(rx_bps ?? 0) + (tx_bps ?? 0)` (first port wins ties), labels it `(RDMA |Ethernet )<port.port>`, and formats `"↓ <rx>  ↑ <tx>"` with `null` as `"Gap"`, rates `>= 1073741824` B/s (`1 GiB/s`) as `<compact> GiB/s`, and lower rates via `window.cendele.seriesValue` (`MiB/s` or `<0.01 MiB/s`). When `offline`, `awaiting`, `gap`, or no port is present, `.port-summary` shows `"Network"` and `"Offline"`, `"Awaiting data"`, `"Gap"`, or `"Unavailable"` respectively.

## Responsive layout and breakpoints

`src/overview/assets/overview.css` applies `font-variant-numeric: tabular-nums` and `overflow-wrap: anywhere` to `#monitor` and `.spark-card` so long Spark names wrap without horizontal page scrolling down to 320 CSS pixels. `#timeline` sets `touch-action: pan-y` so vertical touch gestures scroll the page while horizontal drags scrub the timeline.

- `max-width: 950px`: `.legend` wraps to full width (`width: 100%`) and each [model row](services.md) becomes a card with one line of readings.
- `max-width: 760px`: `.plot-body` narrows axis tracks to `2.3em 1fr 2.85em` (`2.7em 1fr` on the overview, which has one axis) at `0.75rem`, `.plot-window` switches vertical grid lines from `20%` spacing to `calc(100% / 3)`, and `.ticks span:nth-child(2)` and `:nth-child(5)` hide so 4 time ticks remain.
- `max-width: 600px`: `.cluster-title` uses `display: contents`, model cards show their readings in two lines, `.time-controls` spans `100%` width with `#view-time` flexing and `#earlier`/`#later` enlarging to `2.25rem` tall, and `#back-live` pins to the top-right corner of `.plot-head`.

## Respond to losses

Browser snapshot polling, setting `window.cendele.connected`, rendering `#connection-warning` with the last update time, and dispatching `cendele:disconnected` belong to [Shared wire, hook, and browser contracts](../registration/contracts.md). Per-Spark contact states (`awaiting`, `online`, `offline`) and sensor freshness belong to [Contact and sensor freshness](../history/freshness.md), and window eviction and boot-restart expiry belong to [Snapshot pagination and browser cache](../history/snapshot.md). Overview handles its own timeline presentation in four steps:

1. On the first `render()` with a snapshot, `restoreSelection()` reads `?at=` from `location.search`, splits on `.`, converts the slot via `Number()`, and requires `boot === state.snapshot.boot`, canonical string equality `at === boot + "." + slot`, and `history.select(slot)` returning `true`. Any mismatch calls `history.select(null, true)`.
2. On `cendele:selection`, `timeline.js` sets `#selection-notice` (`role="status"`) to `"Selection expired. Showing live readings."` when `event.detail.expired` is `true` (and `""` otherwise) and calls `render()`.
3. On `cendele:disconnected` (or at initialization when `document.documentElement.dataset.connection === "disconnected"`), `timeline.js` calls `controls(false)` when a snapshot exists (setting `#view-time` to `"Hub disconnected · HH:MM:SS"`) or sets `#view-time` to `"Hub disconnected"`, `data-live="false"`, `aria-valuetext="Hub disconnected"`, disables `#timeline`, `#earlier`, and `#later`, and hides `#back-live` when disconnected before any snapshot arrives; it also clears `#reporting` and `#selection-notice` and sets `#plot-state` to `"Hub disconnected · Chart paused"`. `overview.css` rules matching `[data-connection=disconnected]` mute traces, speed lines, `.inference-trend`, cluster figures, model readings and hardware fields, color `#view-time` and `#plot-state` with `--warn`, and hide `#plot-hint`.
4. When polling reconnects, `cendele:history` runs `render()`, re-enabling controls and preserving the selected slot if it remains within `[oldest, now]` on the same Hub boot; live per-Spark contact warnings continue updating independently on each Spark card while a historical second is selected.

## Limits

- `#monitor` remains hidden when zero Sparks are registered.
- Collapsed overview Spark cards summarize only the single busiest network port; expand `<details class="hardware">` or open Spark detail for every port.

## Decisions

- [Keep one selected second across the dashboard](../../adr/0008-shared-selection.md)
- [Show every model service on the overview and the busiest port on each card](../../adr/0015-every-model-on-the-overview.md)
