# Overview findings fragment

## Verified code defects

### 1. Memory-history selection marker misaligned during the first 15 minutes

- **Location:** `src/overview/assets/timeline.js:28-30,201-205,333-335` (compared with `src/history/assets/history.js:62-68` and `src/history/snapshot.blood:8`)
- **Effect:** While `now - oldest < 899` (the first 15 minutes of a Hub boot), the vertical selection marker drawn on each Spark's `.memory-history svg` does not align horizontally with the plotted available-memory line, and its SVG path height (`V160`) exceeds the `0 0 900 96` viewBox.
- **Evidence:** `composeCard()` appends `<path class="marker">` to `.memory-history svg` (`timeline.js:28-30`). `render()` sets every `.marker` path to `"M" + xPosition(selected) + " 0V160"` (`timeline.js:333-335`), where `xPosition(slot)` stretches `[oldest, now]` across `0..899` (`timeline.js:201-205`). By contrast, `history.js:62-68` plots available memory on a fixed 900-second axis (`x = 899 + slot - now` on `viewBox="0 0 900 96"`).

### 2. Collapsed Spark `.port-summary` shows `"Gap"` while offline

- **Location:** `src/overview/assets/timeline.js:269,278-282` (compared with `src/hardware/assets/hardware.js:69,73`)
- **Effect:** While viewing live readings for an offline Spark (`status === "offline"`, `age_ms >= 10000`), `.port-summary` on the collapsed overview card displays `"Network"` / `"Gap"` instead of `"Offline"`, contradicting `hardware.js` on the same card (which renders `"Offline"`). For a newly paired Spark in `"awaiting"` state (`age_ms === null`), `.port-summary` renders `"Unavailable"` instead of `"Awaiting data"`.
- **Evidence:** `showReadings()` computes `const gap = live ? agent.age_ms >= 1000 : !sample` (`timeline.js:269`) and renders `summary.lastElementChild.textContent = gap ? "Gap" : "Unavailable"` whenever `!port || gap` (`timeline.js:278-282`) without checking `agent.status === "offline"` or `"awaiting"`.

### 3. First-load disconnect leaves `#view-time` stuck at `"Connecting…"`

- **Location:** `src/overview/page.blood:14` and `src/overview/assets/timeline.js:343-348` (with `src/registration/assets/snapshot.js:46-48`)
- **Effect:** If the initial `/api/v1/snapshot` fetch fails before any snapshot succeeds on a dashboard with registered Sparks, `#monitor` is visible (`timeline.js:55`), but `#view-time` stays `"Connecting…"` and `#plot-state` stays blank instead of showing `"Hub disconnected"` and `"Hub disconnected · Chart paused"`.
- **Evidence:** `page.blood:14` initializes `<span id="view-time">Connecting…</span>`. `snapshot.js:46-48` dispatches `cendele:disconnected` only when `wasConnected` was `true`. `timeline.js:343-348` updates `#view-time` and `#plot-state` for disconnection only inside the `cendele:disconnected` listener (and `controls(false)` also assumes `state.snapshot` is non-null).

## Test-coverage gaps

- `#earlier` and `#later` step buttons and their boundary-disabled states (`src/overview/assets/timeline.js:85-86,111-112`) are not exercised by `tests/cases/VIEW-01.py` or `tests/live/VIEW-01.py`.
- `#back-live` keyboard focus restoration to `#timeline` (`src/overview/assets/timeline.js:94-97`) is not asserted by `tests/cases/VIEW-01.py` or `tests/live/VIEW-01.py`.
- Collapsed Spark card `.port-summary` busiest-port selection (`max(rx_bps + tx_bps)`), `>= 1 GiB/s` formatting (`src/overview/assets/timeline.js:274-292`), and `<details class="hardware">` expansion (`src/overview/page.blood:80`) are not asserted by `tests/cases/VIEW-01.py` or `tests/live/VIEW-01.py`.
- `#source-name`, `#engine-source` (single vs multi-service, non-`"service"` engine scope, and `first_count` label at `src/overview/assets/timeline.js:183-192`), and `#reporting` warning toggling (`src/overview/assets/timeline.js:296-298`) are not directly asserted by `tests/cases/VIEW-01.py` or `tests/live/VIEW-01.py`.
