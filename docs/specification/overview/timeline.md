# Compare a selected second
[Overview](README.md) · [System specification](../README.md)

The [selection decision](../../adr/0008-shared-selection.md) applies to both the overview and Spark detail. The [Hub window](../history/window.md) owns time and gaps.

## Follow a slowdown

1. Compare generation with first-token latency. Read [model performance](../inference/performance.md) per engine and check [membership](../membership/review.md) before interpreting a partial total.
2. Use the timeline slider with a pointer, touch or the arrow keys to select one second. The selected state includes the Hub boot ID and slot in `?at=BOOT.TICK`. Use only a point at that exact slot. Match by agent ID, endpoint and service generation. Do not join a line across a missing reading or a change in series identity.
3. Follow a Spark link to compare [hardware readings](../hardware/readings.md). Keep the selected second and its [Hub time label](../history/window.md) when navigating back. Use **Back to live** to follow new readings. Expand **Memory history & network** on the overview or open the detail page to compare individual ports.

## Respond to losses

Keep current connection warnings independent of a historical selection. Update `window.cendele.connected` before dispatching `cendele:disconnected` so every panel sees the same state. Display the last update on browser disconnection. On recovery request a new snapshot. If the Hub boot changed or the window passed the selected tick, announce expiry and return to live.
