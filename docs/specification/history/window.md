# Observation window and contact state
[History](README.md) · [System specification](../README.md)

The [retention decision](../../adr/0003-receipt-time-window.md) governs this extension to [report admission](../registration/pairing.md#observation-admission).

## Assign a report

1. Anchor a source tick to the Hub’s monotonic receipt slot. Use tick offsets for a continuous source with up to one second of jitter. Re-anchor after reconnect or a larger drift. Preserve gaps and prefer the newest valid observation on a collision.
2. Keep slots from the current Hub second minus 899 through the current second. Hold future points until their time arrives. Evict by elapsed time even without a browser. At startup bind the Hub slot to the wall second once. For the entire boot, derive each label from that fixed offset. The snapshot’s `wall` is the Unix second assigned to `now`. Reading both clocks anew on each request can shift the same point by one second across views. Clock corrections during a run do not retime history. Certificates and sessions still use the system clock.
3. Derive statistics in source order. The `derive_history` extension runs on admission and `project_history` runs for a snapshot. `history_source` exposes the preceding observations needed for a one-minute counter difference. `history_point` resolves a specific retained second. The `history_eligible` extension supplies eligible deployment identities.

## Read the window

1. `GET /api/v1/snapshot` supplies `boot`, `now`, `wall`, `oldest`, `cursor`, `reset` and `agents`. Use the returned opaque cursor for the next update. An invalid or expired cursor or a different boot requests replacement of the browser cache. When a full response exceeds the page budget, follow the cursor while `more` is true. The [HTTPS adapter](../../../src/access/native/https.c) limits outstanding snapshot payloads to 16 MiB across viewers. It rejects excess with 503 and releases the reservation on send or disconnect.
2. Each agent carries its ID, name, latest observation, status, contact age in milliseconds, per-series freshness and an ordered point list. Each point includes the slot, receipt time in milliseconds and observation. The browser looks up the exact slot with `window.cendele.history.point(id, slot)`. An absent point stays blank.
3. A Spark awaits its first report. Every valid report counts as contact. A missing measurement leaves an immediate gap and becomes stale at 3,000 ms since its last valid receipt. An unseen sensor is unavailable. At 10,000 ms without a report the Spark is offline. A disconnected browser preserves the last update time and marks the connection lost independently.

The `contact_lapsed(id)` hook suppresses an old service identity on initial page render when the next report is missing. A snapshot provides its contact age to the browser.

When peer evidence completes a group in the same slot, `history_revise` replaces its membership on existing points for that slot. A visible change receives a new cursor revision. Pending points remain hidden until their slot. Neither path advances contact age or rewrites measurements.
