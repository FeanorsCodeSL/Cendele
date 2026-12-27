# History findings fragment

Verified code defects and test-coverage gaps found in `history` during documentation verification, ready for T12 consolidation into `plans/documentation-findings/investigation.md` for `/triage`.

## Code defects

### Pending future-slot overwrite on re-anchored arrival (`src/history/native/history.c:61,92`)

- **Location:** `src/history/native/history.c:61` (`CREATE TABLE pending(id TEXT PRIMARY KEY, slot INTEGER, ms INTEGER, keys TEXT, point TEXT);`) and `src/history/native/history.c:92` (`INSERT OR REPLACE INTO pending VALUES(?,?,?,?,?)`).
- **Effect:** Because `pending` keys solely on agent `id` rather than `(id, slot)`, admitting a second report for the same agent before a jitter-held future point (`slot == now + 1`) promotes silently overwrites and drops that held future point, leaving a false gap at `now + 1` (or discarding the prior tick's data and freshness keys).
- **Evidence:** When report A arrives early (anchored to `slot = now + 1`), `hub_history_add` stores it in `pending` under `id` and `hub_history_advance` leaves it in `pending` because `slot > now`. If report B arrives for the same `id` before `now` advances (for example after a session rotation or re-anchoring to `slot = now`), `INSERT OR REPLACE INTO pending` overwrites report A's row before promotion, permanently losing report A from `points` and `seen`.

## Test-coverage gaps

### 1. Mid-run wall-clock jump stability

- **Gap:** No automated or live test mutates the Hub's wall clock mid-run to verify that retained monotonic slots keep their original wall-time labels, order, and retention across an OS clock step.
- **Evidence:** `RollingWindow.test_selected_slot_has_one_time_label_across_ticks_cursors_and_viewers` (`tests/cases/LIVE-01.py:12-20`) verifies that `wall - (now - first.now) == first.wall` across advancing monotonic ticks (`start + 990`, `start + 1010`, `start + 7215`), cursor polls, and a second viewer, without stepping `hub_now()` mid-boot.

### 2. Slow browser-tab recovery and 16 MiB queued snapshot `503 Retry-After: 1`

- **Gap:** No test verifies browser recovery (`snapshot.js` + `history.js`) across multi-page `more: true` snapshots for a slow tab, and no test saturates the 16 MiB `snapshot_budget` in `src/access/native/https.c:15,244-251` to prove HTTP `503` with `Retry-After: 1` and budget release on send or disconnect.
- **Evidence:** `RollingWindow.test_slow_consumer_cannot_hold_up_reports_or_force_an_unbounded_response` (`tests/cases/LIVE-01.py:104-120`) uses raw HTTPS `Channel` clients to stall one reader and manually loops while `page["more"]` is `true`, without running Chromium or exceeding 16 MiB of queued responses.

### 3. Rendered stale-warning age text in Chromium

- **Gap:** No automated or live test asserts the rendered `"· Memory stale · <N> s ago"` age string produced by `src/history/assets/history.js:84-86`.
- **Evidence:** `tests/live/LIVE-02.py:106-108` checks `3000 <= stale["sensor_age_ms"] < 5000` (from JSON) and `"stale" in stale["warning"]` without checking for the `"s ago"` age text; `tests/cases/LIVE-02.py:82-100` (`check_browser_recovery`) opens Chromium only after `memory_available` has already recovered to `"0 GiB"`.

### 4. Post-reconnect gap preservation in the browser

- **Gap:** No automated or live browser test inspects a silent or missing slot after reconnecting from a Hub disconnection to verify that reconnection preserves missing data as a gap rather than turning it into zero.
- **Evidence:** `MissingReadings.check_browser_recovery` (`tests/cases/LIVE-02.py:86-99`) checks `"Gap"` at slot `start // 1000 + 15` before blocking `/api/v1/snapshot` and checks only `"Online"` and `"0 GiB"` after reconnecting; `tests/live/LIVE-02.py:124-135` checks only `window.cendele.connected` and cleared `"Hub disconnected"` after reconnecting.
