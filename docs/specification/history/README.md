# History
[System specification](../README.md)

History owns the volatile 900-second Hub observation window, monotonic receipt-time anchoring, cursor-paginated snapshots, contact and per-series sensor freshness, and the browser history cache; read this capability when changing time alignment, retention, snapshot pagination, freshness thresholds, or client slot lookup. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

- In-memory 900-second Hub observation storage (`contact`, `source`, `pending`, `points`, `seen`), boot identity, fixed boot `wall_epoch`, and monotonic receipt-time anchoring.
- Cursor-paginated `GET /api/v1/snapshot` response projection, page budgeting, and browser history caching, slot selection, and memory SVG plotting.
- Spark contact states (`awaiting`, `online`, `offline`), per-series sensor freshness keys and warning thresholds (`fresh`, `missing`, `stale`, `unavailable`), and server-rendered initial-reading hooks.

## How it behaves

- [History](window.md) anchors each admitted report once and passes its slot and monotonic receipt time to `derive_history` before insertion. It retains 900 one-second slots in process memory with a fixed boot `wall_epoch`. Per-`(id, slot)` pending points survive earlier re-anchors, and admission order prevents delayed promotion or same-slot membership revisions from rewinding live readings. History clears `engine.buckets` from plotted points and retains 60 raw observations per agent in source order.
- `GET /api/v1/snapshot` projects per-agent state and cursor-paginated revisions under a 4 MiB page budget and a 16 MiB queued-response cap (`503` with `Retry-After: 1`), while `history.js` caches retained slots, renders gap-preserving SVG memory lines, and exposes `window.cendele.history` in [Snapshot pagination and browser cache](snapshot.md).
- Contact age transitions Sparks from `awaiting` to `online` and at 10,000 ms to `offline`, per-series freshness tracks up to 1,024 keys per Spark through `fresh`, `missing` (1,000 ms or immediate omission), `stale` (3,000 ms), and `unavailable`, initial-render hooks guard SSR output, and `history.js` switches card labels on Hub disconnection in [Contact and sensor freshness](freshness.md).

## Where to change it

| Change | Start in |
|---|---|
| History package manifest | `src/history/package.blood` |
| Hub role hooks (`start_features`, `tick_features`, `report_admitted`, `snapshot_view`, `contact_lapsed`, `initial_reading`, `overview_panels`, `detail_panels`) and C link configuration | `src/history/feature.json` |
| History C FFI declarations on `Hub` | `src/history/history.ffi` |
| Receipt-time anchoring, retention, `history_now_ms`, `history_source`, `history_point`, and `history_revise` | `src/history/window.blood` |
| `measured_keys`, `contact_age`, `contact_status`, `sensor_status`, `memory_freshness`, and `history_reading` | `src/history/freshness.blood` |
| `history_assets`, `history_cursor`, `visible_history`, and `history_snapshot` | `src/history/snapshot.blood` |
| In-memory SQLite tables, `CLOCK_MONOTONIC` and test clock, `wall_epoch`, cursor pagination, and JSON revision queries | `src/history/native/history.c` |
| Browser history cache, `window.cendele.history`, `cendele:{history,selection,reset}` events, SVG trace, and card status rendering | `src/history/assets/history.js` |
| Card history status colors, SVG chart layout, and disconnected trace styling | `src/history/assets/history.css` |

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Observation window and contact state](window.md) | `src/history/window.blood`, `src/history/native/history.c`, `src/history/history.ffi`, `src/history/feature.json`, `src/history/package.blood` | `tests/blood/history/hub/window_tests.blood`, `tests/cases/LIVE-01.py`, `tests/live/LIVE-01.py`, `tests/support/history.py` |
| [Snapshot pagination and browser cache](snapshot.md) | `src/history/snapshot.blood`, `src/history/native/history.c`, `src/history/assets/history.js`, `src/history/assets/history.css`, `src/access/native/https.c` | `tests/blood/history/hub/window_tests.blood`, `tests/cases/LIVE-01.py`, `tests/live/LIVE-01.py`, `tests/cases/LIVE-02.py`, `tests/support/history.py` |
| [Contact and sensor freshness](freshness.md) | `src/history/freshness.blood`, `src/history/native/history.c`, `src/history/feature.json`, `src/history/assets/history.js` | `tests/blood/history/hub/window_tests.blood`, `tests/cases/LIVE-02.py`, `tests/live/LIVE-02.py`, `tests/support/history.py` |

User-facing acceptance criteria live in the [product contract](stories/window.md); executable verification commands live in the [verification playbook](../../agents/verify.md).

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| Additional viewers share one collected window without triggering extra reports | Advance 901 seconds across 0, 1, and 2 viewers and compare 60 consecutive readings across two Chromium tabs | `RollingWindow.test_rolling_window_is_shared_bounded_and_volatile` (`tests/cases/LIVE-01.py`), `main` (`tests/live/LIVE-01.py`) |
| Each monotonic slot maps to one consistent wall-time label across ticks, cursors, and viewers within a boot | Compare `wall - (now - first.now)` across advancing ticks, cursor polls, and a second viewer | `RollingWindow.test_selected_slot_has_one_time_label_across_ticks_cursors_and_viewers` (`tests/cases/LIVE-01.py`) |
| Membership and observations share the assigned second while retaining the actual receipt time | Promote a worker and a competing head together and compare their points with the live matches and unchanged earlier head | `PendingChoices.test_future_pending_competing_head_revokes_only_at_assigned_slot` (`tests/cases/GROUP-01.py`) |
| Jitter within 1,000 ms stays aligned, re-anchored reports preserve held future slots, missed reports leave blank slots, collisions keep the newest observation, and rejected duplicates do not refresh contact age | Submit early, delayed, skipped-tick, re-anchored, colliding, duplicate, and superseded reports and inspect retained points, `freshness`, and `age_ms` | `receipt jitter keeps consecutive source ticks on the same axis` (`tests/blood/history/hub/window_tests.blood`), `RollingWindow.test_jitter_future_reports_replacement_and_stale_generation` (`tests/cases/LIVE-01.py`), `RollingWindow.test_reanchored_report_preserves_held_future_slot` (`tests/cases/LIVE-01.py`) |
| Retention stays bounded to 900 slots in memory with no telemetry written to `/data`, and Hub restart invalidates old cursors while retaining registered Sparks as awaiting data | Advance 901 seconds, compare `/data/*` checksums, test expired-cursor reset, and restart the Hub | `cursor accepts the oldest visible slot and rejects prior and impossible positions` (`tests/blood/history/hub/window_tests.blood`), `RollingWindow.test_rolling_window_is_shared_bounded_and_volatile` (`tests/cases/LIVE-01.py`), `main` (`tests/live/LIVE-01.py`) |
| A stalled snapshot consumer neither blocks report admission nor forces an unbounded response | Open a stalled snapshot socket while admitting 901 large observations and draining paginated cursor pages | `RollingWindow.test_slow_consumer_cannot_hold_up_reports_or_force_an_unbounded_response` (`tests/cases/LIVE-01.py`) |
| A measured zero stays fresh, an omitted sensor becomes missing immediately and stale at 3,000 ms while the Spark stays online, 10,000 ms of silence marks the Spark offline with unfilled recovery gaps, and Hub disconnection displays separately from Spark offline | Report zero, omit `memory_available`, pause all reports for 10 s, resume, and block `/api/v1/snapshot` in Chromium | `a zero is fresh before the missing interval and ages out of a stale warning` (`tests/blood/history/hub/window_tests.blood`), `MissingReadings.test_silence_is_distinct_from_an_omitted_sensor_a_zero_and_a_new_pairing` (`tests/cases/LIVE-02.py`), `MissingReadings.check_browser_recovery` (`tests/cases/LIVE-02.py`), `main` (`tests/live/LIVE-02.py`) |

## Surface

| Entry point | Authorization | Side effects | Response |
|---|---|---|---|
| `window.cendele.history.selected` | Authenticated dashboard page (`history.js`) | None | Current selected monotonic Hub slot (`number`) or `null` in live mode |
| `window.cendele.history.point(id, slot)` | Authenticated dashboard page (`history.js`) | None | Frozen cached point object for agent `id` at exact `slot`, or `null` when absent |
| `window.cendele.history.points(id)` | Authenticated dashboard page (`history.js`) | None | Frozen array of cached points for agent `id`, sorted ascending by `slot` |
| `window.cendele.history.select(slot, expired)` | Authenticated dashboard page (`history.js`) | Updates selected slot, re-renders Spark cards, and dispatches `cendele:selection` when accepted | `true` when `slot` is `null` or a safe integer in `[snapshot.oldest, snapshot.now]`; `false` otherwise |
| `cendele:history` (`CustomEvent` on `document`) | Authenticated dashboard page (`history.js`) | None | `event.detail` carries the applied snapshot payload after cache update and render |
| `cendele:selection` (`CustomEvent` on `document`) | Authenticated dashboard page (`history.js`) | None | `event.detail` carries `{ slot, expired }` after `select` succeeds |
| `cendele:reset` (`CustomEvent` on `document`) | Authenticated dashboard page (`history.js`) | None | `event.detail` carries the replacement snapshot after the browser cache clears on `snapshot.reset` or a changed `boot` |

`GET /api/v1/snapshot` is listed in [Registration](../registration/README.md#surface), and `/assets/history.js` and `/assets/history.css` are served through [Access](../access/README.md#surface). Internal Hub hooks registered by `src/history/feature.json` are documented in [Shared wire, hook, and browser contracts](../registration/contracts.md) and History's topics.

## Architectural decisions

- [Keep one volatile window anchored to Hub receipt time](../../adr/0003-receipt-time-window.md)
- [Bind one wall-clock epoch per boot and bound snapshot memory](../../adr/0500-fixed-wall-epoch-and-snapshot-bounds.md)

## Topics

- [Observation window and contact state](window.md): Monotonic receipt-time anchoring, 900-second retention and eviction, fixed boot `wall_epoch`, raw source buffer, and same-slot membership revision.
- [Snapshot pagination and browser cache](snapshot.md): Cursor validation, 4 MiB page and 16 MiB queued payload caps, snapshot schema, and the browser cache and SVG renderer.
- [Contact and sensor freshness](freshness.md): Spark contact states, per-series freshness keys and thresholds, initial-render hooks, and card disconnect reaction.
