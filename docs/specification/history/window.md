# Observation window and contact state
[History](README.md) · [System specification](../README.md)

This topic owns volatile Hub history initialization, monotonic receipt-time anchoring, 900-second retention and eviction, the fixed boot `wall_epoch`, Hub read helpers, and same-slot membership revision; read it when changing `src/history/window.blood` or `src/history/native/history.c`. Report admission precedes this pipeline in [Observation reporting and admission](../registration/reporting.md).

## Startup and volatile storage

1. `start_history` in `src/history/window.blood` runs on the Hub `start_features` hook (`src/history/feature.json`), generates a 32-character lowercase hex `boot` identifier via `random_hex(32)`, and calls `Hub.history_start(boot)`.
2. `hub_history_start` in `src/history/native/history.c` validates the 32-byte boot string, opens an in-memory SQLite database (`:memory:`) with `PRAGMA temp_store=MEMORY;`, and binds `wall_epoch = hub_now() - (int64_t)(hub_history_clock(NULL, 0) / 1000)` once for the entire Hub process.
3. `hub_history_start` creates five volatile tables: `contact(id, anchor)` for per-agent `Timeline` state, `source(id, slot, observation)` for raw admitted `Observation` payloads, `pending(id, slot, ms, admitted, keys, point)` with `PRIMARY KEY(id, slot)` for newly admitted points awaiting promotion, `points(revision, id, slot, admitted, point)` with `UNIQUE(id, slot)` for visible slots, and `seen(id, name, slot, ms)` with `PRIMARY KEY(id, name)` for sensor freshness. Each `hub_history_add` call assigns a strictly increasing process-wide `admitted` sequence so live observation lookup stays ordered by admission even when delayed promotion or membership revision allocates a newer `revision`. Because all five tables live in process memory, restarting the Hub discards history while durable registrations in `/data/hub.db` survive.
4. `hub_history_clock` reads `CLOCK_MONOTONIC` in milliseconds in release builds and aborts if `clock_gettime` fails. In test builds compiled with `CENDELE_TESTING`, it checks `/tmp/cendele-history-ms` first and otherwise accepts a `history_ms=<u64>` query parameter (up to `9,007,199,254,740,991`) when `CENDELE_TEST_TIME` is set, latching the injected value and falling back to `hub_now() * 1000`.
5. `hub_history_wall(slot)` computes `wall_epoch + (int64_t)slot` so every monotonic slot keeps one wall-second label for the lifetime of the Hub boot regardless of later system-clock adjustments. Certificate and session lifetimes still use the system clock in [Hub trust and sessions](../access/hub.md).

## Admission and receipt-time anchoring

1. Registration invokes the `report_admitted(id, observation)` hook (`src/history/feature.json`), which calls `record_history(id, observation)` in `src/history/window.blood`.
2. `record_history` reads receipt time `ms = Hub.history_clock(field("query", 2048))`, decodes `Observation` from `observation`, and runs `advance_window(ms)`. If decoding fails, it performs only a time advance via `advance_history(ms)` and returns.
3. `record_history` calls `anchor_time(contact(id), sample.generation, sample.tick, ms)` once. When `sample.generation == previous.generation`, `sample.tick == previous.tick + 1`, and `|ms - (previous.anchor_ms + 1000)| <= 1000`, it returns `previous.anchor_ms + 1000`. A new generation, non-consecutive tick, or drift larger than 1,000 ms re-anchors to receipt time `ms`. The assigned slot is `anchored / 1000`.
4. `derive_history(id, sample, ms, slot, mut fields)` appends top-level point fields before insertion. [Membership](../membership/matching.md#source-admission-and-streak-tracking) uses the assigned slot for point revisions and receipt time for live admission. [Inference](../inference/performance.md#derive-service-readings) still reads the preceding `history_source(id)` buffer.
5. `record_history` encodes `Timeline { generation, tick, anchor_ms: anchored, contact_ms: ms }` and computes `keys = std.json.encode(measured_keys(sample))` before modifying `sample`.
6. `record_history` clears `engine.buckets` on every engine of every service in `sample`, encodes the stripped `plotted` observation, and formats the point JSON as `{"slot":<slot>,"receipt_ms":<ms>,"observation":<plotted><fields>}`.
7. `record_history` updates Registration's temp `live` table via `Hub.assign_latest_slot(id, slot)`, calls `Hub.history_add(id, timeline, slot, ms, keys, point, observation)` to upsert `contact` and `pending`, append the unstripped `observation` to `source`, and trim `source` for `id` to the 60 most recent rows (`rowid` order), and runs `advance_window(ms)` again.

## Retention, promotion, and eviction

1. `oldest_slot(now)` returns `0` when `now < 899` and `now - 899` otherwise, defining the inclusive 900-second window `[oldest_slot(now), now]`.
2. `advance_window(ms)` computes `now = ms / 1000` and `oldest = oldest_slot(now)`, then invokes `Hub.history_advance(now, oldest)` and `Hub.expire_latest(oldest)`. On each one-second timer tick, snapshot and initial reading, `advance_history(ms)` calls `advance_window(ms)` followed by `history_advanced(ms)` to reconcile derived state. A valid report advances the window before and after insertion and reconciles derived state once through `derive_history`.
3. `Hub.history_advance(now, oldest)` promotes every `pending` row with `slot <= now` into `points` in ascending `slot` order using `INSERT OR REPLACE` (preserving each row's `admitted` sequence, replacing same-slot collisions with the newest valid observation, and allocating a fresh `revision`), upserts each promoted row's `keys` into `seen` by computing `max(seen.slot, excluded.slot)` and `max(seen.ms, excluded.ms)` independently per `(id, name)` (so delayed promotion of an earlier-received future slot keeps the latest slot for eviction and the latest receipt time for freshness without rewinding), deletes promoted rows from `pending`, and deletes expired rows with `slot < oldest` from `points`, `source`, and `seen`. A report anchored to a future slot (`slot > now`) remains hidden in `pending` until `now >= slot`.
4. `Hub.expire_latest(oldest)` (`src/registration/native/hub_registration.c`) clears `live.latest` and `live.latest_slot` to `NULL` for agents with `latest_slot < oldest` whenever `oldest` advances, preserving session generation and replay sequence tracking.

## Shared Hub reads and membership revision

1. `history_now_ms()` returns `Hub.history_clock("")` for Hub capabilities that evaluate elapsed monotonic time.
2. `history_source(id)` decodes the up to 60 retained raw `Observation` payloads (with `engine.buckets` intact) in arrival `rowid` order for one-minute counter and histogram derivations.
3. `history_point(id, slot)` checks `oldest_slot(now) <= slot <= now` against `history_now_ms() / 1000` and returns the stored point JSON from `points` or `"null"` when absent or outside the window. The `history_eligible` hook is owned by [Worker corroboration and matching](../membership/matching.md), not History.
4. `history_revise(id, slot, member, json)` returns immediately unless `member == "membership"` and `json` is non-empty. It calls `Hub.history_revise(id, slot, "$.membership", json)`, which executes two updates in `src/history/native/history.c`: updating `pending` in place where `(id, slot)` matches and `$.membership` already exists with a different value (keeping future points hidden), and executing `INSERT OR REPLACE INTO points` for matching visible rows whose existing `$.membership` value differs (allocating a new `revision` for cursor polls). Neither update modifies `contact`, `seen`, `source`, `receipt_ms`, or `observation`.

## Limits

- Boot identifier length: 32 lowercase hex characters (`src/history/window.blood`, `src/history/native/history.c`).
- Window length: at most 900 one-second slots (`[oldest_slot(now), now]`, clamping `oldest_slot(now)` to `0` when `now < 899`).
- Receipt-time anchoring jitter bound: `±1,000 ms` around `previous.anchor_ms + 1000` for consecutive ticks (`tick == previous.tick + 1`) within the same `generation`; any non-consecutive tick, new generation, or larger drift re-anchors to `ms`.
- Raw `source` retention: at most 60 rows per agent (`OFFSET 59` in `src/history/native/history.c`), also evicted when `slot < oldest`.
- Pending slot capacity: `pending` uses `PRIMARY KEY(id, slot)` with `INSERT OR REPLACE` (`src/history/native/history.c`), so a re-anchored report targeting an earlier slot preserves any unpromoted future `slot = now + 1` row for the same agent while same-`(id, slot)` collisions still replace with the newest observation.
- Internal `history_read` buffer cap: see [Snapshot pagination and browser cache](snapshot.md#limits) (`src/history/window.blood` allocates from a 1,024-byte initial buffer).
- Report query buffer for test clock injection: 2,048 bytes (`src/history/window.blood`, `src/history/native/history.c`), with injected `history_ms` capped at `9,007,199,254,740,991` (`2^53 - 1`).
- Revision target restriction: `history_revise` accepts only `member == "membership"` and mutates only an existing `$.membership` JSON path.

## Decisions

- [Keep one volatile window anchored to Hub receipt time](../../adr/0003-receipt-time-window.md)
- [Bind one wall-clock epoch per boot and bound snapshot memory](../../adr/0500-fixed-wall-epoch-and-snapshot-bounds.md)
