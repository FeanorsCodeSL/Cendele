# Shared wire, hook, and browser contracts
[Registration](README.md) · [System specification](../README.md)

Read this for the shared JSON wire structs in `contracts.blood`, the agent and Hub Blood extension hooks, and the browser's shared one-second snapshot reader (`window.cendele`) and roster updater.

## Shared wire structs

`src/registration/contracts.blood` declares the JSON wire contract in `namespace access` and is compiled into both Hub and agent binaries via `"shared": ["contracts.blood"]` in `src/registration/feature.json`. Fields marked `@std.Json(omit_empty)` are omitted when absent or empty; a measured zero is preserved as `0`. Collection and range limits are owned by [Observation reporting and admission](reporting.md#validate-and-admit-observations-on-the-hub), and per-series freshness keys are owned by [Contact and sensor freshness](../history/freshness.md).

- `Observation` carries `version: u64`, `generation: str`, `sequence: u64`, `tick: u64`, `timestamp: u64`, `measurements: Measurement`, `services: Vec<ServiceEvidence>`, `peers: Vec<PeerEvidence>`, optional `stopped: Vec<str>`, optional `addresses: Vec<str>` (host interface IP addresses), and optional `driver: GpuDriver`.
- `stopped` lists endpoints on this Spark whose engines the agent has confirmed stopped. The agent repeats each endpoint while it tracks the stop and omits the field when empty. An omitted service, an absent field and `missing_seconds` alone give no evidence of a stop. The Hub preserves the markers in the latest observation and [retained points](../history/snapshot.md) for [model visibility](../overview/services.md#lines-and-rows).
- `GpuDriver`: `version: str` (NVIDIA kernel driver version), `source: str` (`shared`, `nvml` or `none`: where GPU readings come from), and `support: str` (`supported`, `unverified`, `unsupported`, or `other` for a machine that is not a DGX Spark).
- `Measurement`: all fields optional (`omit_empty`): `memory_total: Option<u64>` (bytes), `memory_available: Option<u64>` (bytes), `memory_stall_pct: Option<f64>` (%), `gpu_pct: Option<f64>` (%), `gpu_watts: Option<f64>` (W), `gpu_celsius: Option<f64>` (°C), `system_celsius: Option<f64>` (°C), `agent_memory: Option<u64>` (bytes: resident memory of the agent process; absent from an agent that does not send it), and `network: Vec<NetworkPath>`.
- `NetworkPath`: `port: str`, `transport: str` (`"ethernet"` or `"rdma"`), optional `rx_bps: Option<f64>` (bytes/s), optional `tx_bps: Option<f64>` (bytes/s), and optional `link: Option<str>`.
- `ServiceEvidence`: `endpoint: str`, `generation: str`, `names: Vec<str>` (safe display names), `engines: Vec<Engine>`, `available: bool`, optional `missing_seconds: Option<u64>`, optional `kind: Option<str>` (`vllm`, `sglang`, `tensorfold`, `llamacpp`, `ollama`, `trtllm`, `nim-vllm` or `nim-sglang`; absent means `vllm`), optional `limited: Option<str>` (why readings are incomplete: `metrics-off`, `slots-off`, `sleep-enabled`, `upgrade`, `runner-unreachable`, `denied` or `unconfirmed`), and optional `coordination: Option<u64>` (the group port in the engine's start command).
- `Engine`: `scope: str`, optional cumulative counters `tokens: Option<u64>` (advances during generation), `completed: Option<u64>` (tokens of finished requests, sent instead of `tokens` by engines that count only at the end) and `first_count: Option<u64>`, optional point-in-time gauges `running: Option<u64>` and `waiting: Option<u64>`, optional cache fraction `cache: Option<f64>`, and optional `buckets: Vec<Bucket>`.
- `Bucket`: `upper_seconds: Option<f64>` (`null` denotes `+Inf`) and cumulative `count: u64`.
- `PeerEvidence`: `local_ip: str`, `local_port: u64`, `remote_ip: str`, `remote_port: u64`, `worker: bool`, and optional `kind: Option<str>` (`vllm`, `sglang` or `tensorfold`: the engine of the local worker on that port).
- `AgentView`: `id: str`, `name: str`, and `latest: Option<Observation>`.
- `Snapshot`: `agents: Vec<AgentView>` (base Hub response for `GET /api/v1/snapshot` before `snapshot_view` extensions).

## Agent collector hooks

`src/registration/registry.blood` defines neutral defaults in `namespace registration` that feature packages extend at build time through `feature.json` `"agent.hooks"` (used by `hardware` and `discovery`):

- `start_collectors()`: invoked once by `run_agent` in `src/registration/sampler.blood` before entering the one-second sampling loop.
- `begin_collection(tick: u64, deadline_ns: u64)`: invoked inside `collect` before reading `/proc/meminfo`, passing the monotonic tick (`>= 1`) and nanosecond collection deadline (`now + 500_000_000`).
- `collect_extra(mut sample: Observation, deadline_ns: u64)`: invoked after `/proc/meminfo` completes to populate optional hardware measurements, discovered services, peer sockets, and host addresses before JSON encoding.

## Hub extension hooks

`src/access/registry.blood` defines neutral defaults in `namespace access` that feature packages extend at build time through `feature.json` `"hub.hooks"`:

- `start_features() -> bool`: runs in `serve()` before binding HTTPS (`registration`, `history`, `membership`).
- `tick_features()`: runs on each 1-second libevent timer tick (`registration`, `history`). History advances Membership through `history_advanced`.
- `agent_request(path: str) -> bool`: handles `POST /api/v1/*` requests with valid `Host` and absent `Origin` (`registration`).
- `admin_request(path: str, csrf: str) -> bool`: handles authenticated admin routes beyond `/`, `/logout`, and `/assets/*` (`registration`, `membership`).
- `overview_panels(csrf: str) -> str`: appends server-rendered HTML fragments to `GET /` (`registration`, `history`, `hardware`, `inference`, `membership`, `overview`).
- `detail_panels(id: str) -> str`: appends server-rendered HTML fragments to `GET /sparks/{agentId}` (`history`, `hardware`, `discovery`, `inference`, `overview`).
- `report_admitted(id: str, observation: str)`: runs immediately after `hub_accept_observation` commits a sanitized observation (`history`).
- `snapshot_view(latest: str, query: str) -> str`: transforms the base `Snapshot` JSON served by `GET /api/v1/snapshot`; defaults to returning `latest` unchanged (`history`).
- `initial_reading(id: str, value: str) -> str`: overrides the initial server-rendered available-memory label inside `spark_card` in `src/registration/roster.blood`; defaults to returning `value` (`history`).
- `contact_lapsed(id: str) -> bool`: reports whether a Spark's contact has lapsed during server rendering; defaults to `false` (`history`).
- `history_advanced(now_ms: u64)` reconciles pending Membership state when [History advances time](../history/window.md#retention-promotion-and-eviction) without admitting a report. A valid report combines this step with admission through `derive_history`.
- `derive_history(id: str, sample: Observation, receipt_ms: u64, slot: u64, mut fields: str)` runs after [History assigns the slot](../history/window.md#admission-and-receipt-time-anchoring) and before raw source insertion. Membership consumes the assigned second and actual receipt time. Inference reads the preceding raw observations in source order.
- `project_history(roster: Snapshot, now_ms: u64, mut fields: str)`: appends top-level derived fields to a history snapshot (`inference`, `membership`).
- `history_eligible(now_ms: u64, mut ids: Vec<str>)`: supplies eligible deployment identifiers for cluster aggregation (`membership`).

## Browser snapshot reader and roster updater

`roster_assets()` in `src/registration/roster.blood` loads `/assets/roster.css`, `/assets/snapshot.js`, and `/assets/roster.js` on `GET /` and `GET /sparks/{agentId}`; `src/membership/review.blood` also loads `/assets/snapshot.js` on `GET /matches`, making `window.cendele`, `cendele:snapshot`, and `cendele:disconnected` available on all three authenticated pages.

`src/registration/assets/snapshot.js` prepends a hidden `<p id="connection-warning" role="alert">` inside `<main>` and exposes `window.cendele` with:

- `snapshot`: most recently parsed snapshot JSON (initially `null`).
- `connected`: current connection boolean (initially `false`).
- `lastUpdate`: `Date` of the last successful snapshot (initially `null`).
- `fields`: frozen unit and divisor registry for `memory_available` (`["GiB", 1073741824]`), `memory_total` (`["GiB", 1073741824]`), `agent_memory` (`["MiB", 1048576]`), `memory_stall_pct` (`["%", 1]`), `gpu_pct` (`["%", 1]`), `gpu_watts` (`["W", 1]`), `gpu_celsius` (`["°C", 1]`), `system_celsius` (`["°C", 1]`), `rx_bps` (`["MiB/s", 1048576]`), `tx_bps` (`["MiB/s", 1048576]`), `tokens_per_second` (`["tokens/s", 1]`), `first_token_ms` (`["ms", 1]`), `average` (`["tokens/s", 1]`: one-minute averaged speed), `running` (`["in progress", 1]`), `waiting` (`["queued", 1]`), and `cache_pct` (`["%", 1]`).
- `seriesValue(key, value)`: returns `"Unavailable"` when `key` is unknown or `value` is not finite; divides `value` by the field's divisor; returns `"<" + display.format(0.01) + " " + unit` (for example `"<0.01 GiB"`) when `0 < scaled < 0.005`; otherwise formats `scaled` with `Intl.NumberFormat(undefined, {maximumFractionDigits: 2})` plus `" " + unit`, retaining measured zero as `"0 <unit>"`. Server-rendered `memory_reading` in `src/registration/roster.blood` matches `seriesValue`, returning `"<0.01 GiB"` for nonzero values below `0.005 GiB` (HTML-escaped by `spark_card`) and `"0 GiB"` only for measured zero.

### Snapshot polling and roster reload flow

1. `refresh()` sends at most one outstanding `fetch` to `/api/v1/snapshot` with `cache: "no-store"` and an `AbortController` timeout of `3000` ms. When `window.cendele.connected` is `true` and `window.cendele.snapshot?.cursor` is present, it appends `?cursor=<encoded>`; after disconnection it omits `cursor` so recovery fetches a full snapshot.
2. If the response status is `401`, `refresh()` redirects via `location.replace("/login")` and stops polling.
3. Any non-OK status, invalid JSON, non-array `snapshot.agents`, network failure, timeout, or browser `offline` event calls `disconnect()`: unhides `#connection-warning` with `"Hub disconnected. Retrying."` (appending `" Last update at <localeTime>."` when `lastUpdate` is set), records whether `document.documentElement.dataset.connection` was already `"disconnected"`, sets `document.documentElement.dataset.connection = "disconnected"`, sets `connected = false`, and dispatches `CustomEvent("cendele:disconnected")` on `document` when transitioning from `connected === true` or entering `"disconnected"` for the first time (including an initial-load failure before any snapshot succeeds).
4. On a valid response, `refresh()` stores `snapshot`, sets `connected = true` and `lastUpdate = new Date()`, hides `#connection-warning`, sets `document.documentElement.dataset.connection = "connected"`, and dispatches `CustomEvent("cendele:snapshot", {detail: snapshot})` on `document`.
5. In `finally`, `refresh()` clears the abort timer (`clearTimeout(deadline)`). After `try/catch/finally` (skipped when `401` returns early), it schedules the next poll after `Math.max(100, 1000 - elapsed)` ms when connected, or `1000` ms when disconnected.
6. On a `pageshow` event with `event.persisted === true`, `snapshot.js` calls `location.reload()` to discard stale back-forward cache state.
7. `src/registration/assets/roster.js` handles `cendele:snapshot` (and runs immediately if `window.cendele.snapshot` is already populated). When `#overview` is present and either the agent count differs from the server-rendered `[data-agent]` cards or any agent ID is missing from the rendered map, it calls `location.reload()` at the same URL so the Hub renders the updated cards. Otherwise, it updates each card's `[data-memory]` text using `window.cendele.seriesValue("memory_available", latest.measurements.memory_available)`, or `"Awaiting data"` when `latest` is `null`.

## Limits

- `Observation` body and collection caps are defined in [Observation reporting and admission](reporting.md#validate-and-admit-observations-on-the-hub).
- `agent_list` FFI read buffer cap in `src/registration/roster.blood`: 8 MiB (`8388608` bytes).
- `GET /api/v1/snapshot` query read cap in `src/registration/roster.blood`: 2,048 bytes.
- Browser polling: 1 Hz target cadence (`Math.max(100, 1000 - elapsed)` ms connected, `1000` ms disconnected), at most 1 in-flight request, `3000` ms abort timeout.

## Decisions

- [Remove a service from live views after 30 seconds of confirmed absence](../../adr/0017-confirm-service-departure.md)
- [Re-encode admitted observations and poll snapshots over HTTP](../../adr/0300-observation-reencode-and-browser-polling.md)
