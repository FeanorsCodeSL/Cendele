# Snapshot pagination and browser cache
[History](README.md) · [System specification](../README.md)

This topic owns `GET /api/v1/snapshot` payload projection, cursor syntax and bounds, snapshot page and queued-response memory limits, and the browser history cache, slot selection API, and memory SVG renderer; read it when changing `src/history/snapshot.blood`, the snapshot queue cap in `src/access/native/https.c`, or `src/history/assets/history.{js,css}`. Route authorization and roster lookup live in [Registration](../registration/README.md#surface); browser polling and `cendele:snapshot` dispatch live in [Shared wire, hook, and browser contracts](../registration/contracts.md).

## Snapshot projection

1. Registration handles `GET /api/v1/snapshot` (`src/registration/roster.blood`), reads `agent_list(false)` (returning `503` if empty), and passes the roster JSON and bounded query string ([Shared wire, hook, and browser contracts](../registration/contracts.md#limits)) to the `snapshot_view(latest, query)` hook, which invokes `history_snapshot(latest, query)` in `src/history/snapshot.blood`.
2. `history_snapshot` reads `ms = Hub.history_clock(query)`, calls `advance_history(ms)` to promote due `pending` rows and evict expired slots, and decodes `Snapshot` from `latest` (returning `"{}"` on decode failure).
3. `history_snapshot` computes `now = ms / 1000`, `oldest = oldest_slot(now)`, `wall = Hub.history_wall(now)`, `boot = history_read("boot", "", 0, 0)`, and `newest = parse_u64(history_read("revision", "", 0, 0)) ?? 0`.
4. `history_snapshot` writes the top-level JSON fields `boot`, `now`, `wall`, `oldest`, `cursor`, `reset`, `more`, and `agents`.
5. For each agent in `roster.agents`, `history_snapshot` computes `age = contact_age(contact(id), ms)` and `status = contact_status(age)`, resolves `agent.latest` via `visible_history(id, status, agent.latest)`, reads `freshness` and ordered `points` for `(first, last]`, derives `memory_status = memory_freshness(freshness, agent.latest)`, and emits `id`, `name`, `latest`, `status`, `age_ms`, `freshness`, `memory_status`, and `points`.
6. `visible_history` returns `.None` (`null` in JSON) whenever `status != "online"`. When `status == "online"`, it reads the newest admitted visible observation from `points` (`history_read("latest", id, 0, 0)` ordered by `admitted DESC LIMIT 1`) so a future `pending` point cannot leak ahead of promotion and delayed promotion or membership revision cannot rewind live readings to an earlier admission; if Registration's `AgentView.latest` has the same `generation` and `sequence`, it returns Registration's copy, otherwise it returns the visible point's observation.
7. Before closing the JSON object, `history_snapshot` invokes `project_history(roster, ms, mut json)` so other Hub capabilities append top-level projections (such as `inference` and `membership`).

## Cursor syntax and pagination

1. `history_cursor(query, boot, now, newest)` inspects `&`-separated query segments for the first segment starting with `cursor=` and requires exactly three `.`-separated parts matching `cursor=<boot>.<slot>.<revision>`.
2. `history_cursor` parses `<slot>` and `<revision>` as `u64` and rejects the cursor (returning `.None`) when `parts[0]` does not match the current `boot`, either integer fails to parse, `slot < oldest_slot(now)`, `slot > now`, or `revision > newest`.
3. When `history_cursor` returns `.None`, `history_snapshot` sets `reset = true` and `first = 0` to deliver the retained window from the beginning. When valid, it sets `reset = false` and `first = revision` so each agent's `points` array contains only rows with `first < revision <= last` ordered by `slot ASC`.
4. `Hub.history_page(first, 4194304)` (`src/history/native/history.c`) scans `points` where `revision > first` ordered by `revision ASC`, adding `length(CAST(point AS BLOB)) + 1` bytes per row and stopping before exceeding the 4 MiB (`4,194,304`-byte) page budget. It returns the highest included revision `last`.
5. `history_snapshot` sets `more = last < newest` and encodes `cursor` as `"<boot>.<now>.<last>"`. Callers drain large snapshots by passing the returned cursor on subsequent requests while `more` is `true`; `snapshot.js` forwards `state.snapshot.cursor` on each poll while connected.

## Queued snapshot payload cap

1. `hub_reply` in `src/access/native/https.c` tracks total queued outgoing bytes for HTTP `200` responses to `/api/v1/snapshot` in `queued_snapshots` against `snapshot_budget = 16 * 1024 * 1024` (16 MiB).
2. When a new snapshot reply has `length > snapshot_budget - queued_snapshots`, `hub_reply` adds `Retry-After: 1` and sends HTTP `503` (`text/plain`) with an empty body without queuing the payload.
3. Otherwise `enqueue_snapshot` copies the response body into a heap allocation attached with `evbuffer_add_reference`, increments `queued_snapshots += length`, and decrements `queued_snapshots -= length` inside `release_snapshot` when libevent finishes transmission or frees the buffer on viewer disconnect.

## Browser cache, selection, and rendering

1. On load, `src/history/assets/history.js` clones `<template id="memory-history">` into every `.spark-card[data-agent]` element, binds `.history-status`, `.history-line`, `.history-end`, and `[data-memory]`, and attaches frozen `window.cendele.history` (`selected`, `point(id, slot)`, `points(id)`, `select(slot, expired)`).
2. When `cendele:snapshot` fires (or immediately if `window.cendele.snapshot` is already present), `receive(snapshot)` detects Hub restart via `boot !== null && boot !== snapshot.boot`, clears the `windows` `Map` on `snapshot.reset || restart`, deletes slots `< snapshot.oldest`, inserts each incoming point frozen under `point.slot`, and dispatches `cendele:reset` with `snapshot` when cleared.
3. If a slot is selected and `restart || selected < snapshot.oldest`, `receive` calls `select(null, true)` to return to live mode and mark the selection expired. It then renders every card and dispatches `cendele:history` with `snapshot`.
4. `select(slot, expired = false)` rejects non-null values that are not safe integers within `[state.snapshot.oldest, state.snapshot.now]` by returning `false`. Otherwise it stores `selected`, re-renders cards when `state.snapshot` exists, dispatches `cendele:selection` with `{ slot, expired }`, and returns `true`.
5. `trace(id, now)` renders `memory_available` across 900 slots (`x = 0..899` mapping to slot `now - 899 + x`) inside `viewBox="0 0 900 96"`, scaling vertically against the maximum finite `memory_total ?? memory_available ?? 0` in that agent's cache (minimum `1`). Any missing slot or non-finite value breaks SVG path continuity with no interpolation; isolated valid points draw `M<x> <y>h0.1`.
6. Card memory readings follow selection and contact state: in live mode (`selected === null`), `render` reads `agent.latest` only when `age_ms < 1000`, displays `"Awaiting data"` for `status === "awaiting"`, displays `"—"` for `status === "offline"`, and displays `"Unavailable"` when `memory_available` is absent or `age_ms >= 1000`; in selected mode, `render` reads `state.history.point(id, selected)?.observation` and replaces `"Unavailable"` with `"Gap"`. `.history-end` displays `new Date(snapshot.wall * 1000).toLocaleTimeString()`.

## Limits

- Snapshot page budget: 4 MiB (`4,194,304` bytes of serialized points per response; `src/history/snapshot.blood`, `src/history/native/history.c`).
- Internal `history_read` cap: 8 MiB (`8,388,608` bytes, growing from a 1,024-byte initial buffer and returning `""` on overflow or size mismatch; `src/history/window.blood`).
- Queued `/api/v1/snapshot` payload cap across all viewers: 16 MiB (`16,777,216` bytes), returning HTTP `503` with `Retry-After: 1` on overflow (`src/access/native/https.c`).
- Snapshot query string cap: defined in [Shared wire, hook, and browser contracts](../registration/contracts.md#limits).
- Cursor validity bounds: exact `boot`, `oldest_slot(now) <= slot <= now`, and `revision <= newest` (`src/history/snapshot.blood`).
- Browser selection bounds: `null` or safe integer within `[snapshot.oldest, snapshot.now]` (`src/history/assets/history.js`).
- Browser chart width: fixed 900 one-second slots (`0..899`) in `viewBox="0 0 900 96"` (`src/history/snapshot.blood`, `src/history/assets/history.js`).

## Decisions

- [Keep one volatile window anchored to Hub receipt time](../../adr/0003-receipt-time-window.md)
- [Bind one wall-clock epoch per boot and bound snapshot memory](../../adr/0500-fixed-wall-epoch-and-snapshot-bounds.md)
