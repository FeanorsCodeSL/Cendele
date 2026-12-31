# Contact and sensor freshness
[History](README.md) · [System specification](../README.md)

This topic owns Spark contact states, per-series freshness key tracking and warning thresholds, server-rendered initial-reading hooks, and the card disconnect display reaction; read it when changing `src/history/freshness.blood`, freshness queries in `src/history/native/history.c`, or warning text in `src/history/assets/history.js`. Browser polling, connection-loss detection, `#connection-warning`, and `lastUpdate` live in [Shared wire, hook, and browser contracts](../registration/contracts.md).

## Contact states and pending timing

1. `contact_age(timeline, ms)` in `src/history/freshness.blood` returns `.None` when `timeline.generation` is empty (no report admitted in the current Hub boot), `.Some(0)` when `ms < timeline.contact_ms`, and `.Some(ms - timeline.contact_ms)` otherwise.
2. `contact_status(age)` maps `.None` to `"awaiting"`, `age >= 10000` (10,000 ms) to `"offline"`, and `age < 10000` to `"online"`.
3. Every admitted report updates `contact.anchor` (`contact_ms = ms`) immediately inside `hub_history_add`, even when individual sensors are omitted or the anchored slot lies in the future (`slot > now`) and waits in `pending`.
4. By contrast, `seen` and `points` update only when `hub_history_advance` promotes `pending` rows at `slot <= now`. A future jitter point therefore refreshes `age_ms` immediately while per-series `freshness` continues aging against the prior promoted point until promotion.

## Per-series freshness keys and thresholds

1. On report admission, `measured_keys(sample)` in `src/history/freshness.blood` extracts keys for every present (`is_some()`) measurement before `record_history` strips `engine.buckets`:
   - Scalar hardware keys: `memory_total`, `memory_available`, `gpu_pct`, `gpu_watts`, `gpu_celsius`, `system_celsius`, `agent_memory`, `memory_stall_pct`.
   - Network keys per `NetworkPath`: `network/<transport>/<port>/rx_bps`, `network/<transport>/<port>/tx_bps`, `network/<transport>/<port>/link`.
   - Service keys per `Engine` of each `ServiceEvidence` with `service.available == true`: `service/<endpoint>/<generation>/<scope>/tokens`, `.../completed`, `.../running`, `.../waiting`, `.../cache`, `.../first_count`, and `.../buckets` (when `engine.buckets` is non-empty).
2. When a row promotes from `pending`, `hub_history_advance` upserts `(id, key, slot, ms)` into `seen`. Snapshot projection reads `history_read("freshness", id, ms, 0)`, which computes `max(0, ms - seen.ms)` for up to 1,024 keys ordered by `ms DESC`.
3. `sensor_status(age)` maps `.None` to `"unavailable"`, `0..999 ms` to `"fresh"`, `1000..2999 ms` to `"missing"`, and `>= 3000 ms` to `"stale"`. A measured `0` is present (`is_some()`), updates `seen`, and remains `"fresh"`.
4. `memory_freshness(freshness, latest)` computes `sensor_status(ages.lookup("memory_available"))` and overrides `"fresh"` to `"missing"` immediately when `latest` is `.Some(sample)` and `sample.measurements.memory_available` is `.None`.
5. When a key's last `slot` falls below `oldest_slot(now)` (900-second eviction), `hub_history_advance` deletes that row from `seen`, so evicted keys disappear from `freshness` and revert to `"unavailable"` instead of staying `"stale"`.

## Initial-render hooks and panel injection

1. `contact_lapsed(id)` (`src/history/feature.json`) returns `true` whenever `(contact_age(contact(id), history_now_ms()) ?? 1000) >= 1000`. Discovery calls `contact_lapsed` in `src/discovery/panel.blood` to omit stale service cards on initial server-rendered HTML when the next report is missing.
2. `initial_reading(id, value)` (`src/history/feature.json`) invokes `history_reading(id)` (`src/history/freshness.blood`) from Registration's `spark_card` (`src/registration/roster.blood`). `history_reading` advances history and returns `"Offline"` for `"offline"`, `"Awaiting data"` for `"awaiting"`, `"Unavailable"` when `age >= 1000 ms`, or the newest visible `points` observation's `memory_available` formatted via `memory_reading(bytes)` (falling back to `"Unavailable"`).
3. `overview_panels` and `detail_panels` (`src/history/feature.json`) invoke `history_assets()` (`src/history/snapshot.blood`), injecting `/assets/history.css`, `<template id="memory-history">`, and `/assets/history.js` into `/` and `/sparks/{agentId}`.

## Browser card warnings and Hub disconnection

1. When `window.cendele.connected` is `true`, `render` in `src/history/assets/history.js` sets each Spark card's `.history-status` text to `"Online"`, `"Online · Memory stale · <floor(freshness.memory_available / 1000)> s ago"` (when `status === "online"` and `memory_status === "stale"`), `"Offline · last report <floor(age_ms / 1000)> s ago"` (when `status === "offline"`), or `"Awaiting data"` (when `status === "awaiting"`), and sets `data-warning="true"` when `memory_status === "stale"` or `status === "offline"`.
2. When `window.cendele.connected` is `false` or `cendele:disconnected` fires from `snapshot.js` (owned by [Shared wire, hook, and browser contracts](../registration/contracts.md)), `history.js` sets every Spark card's `.history-status` to `"Hub disconnected"` with `data-warning="true"` without marking any Spark `"Offline"`. `src/history/assets/history.css` renders `.history-line` in `--muted` while `html[data-connection="disconnected"]` is set.

## Limits

- Missing sensor threshold, `contact_lapsed`, and `history_reading` freshness cutoff: `1,000 ms` (or immediate omission of `memory_available` in `latest`; `src/history/freshness.blood`, `src/history/feature.json`).
- Stale sensor threshold: `3,000 ms` (`src/history/freshness.blood`).
- Offline Spark threshold: `10,000 ms` (`src/history/freshness.blood`).
- Maximum freshness keys returned per agent: `1,024` most recently updated keys (`LIMIT 1024` in `src/history/native/history.c`).
- Freshness key lifetime: evicted once `slot < oldest_slot(now)` (900-second window; `src/history/native/history.c`).

## Decision

- [Keep one volatile window anchored to Hub receipt time](../../adr/0003-receipt-time-window.md)
