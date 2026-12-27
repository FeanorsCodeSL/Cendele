# Keep one volatile window anchored to Hub receipt time

A distributed model needs one timeline across machines whose clocks can disagree. Rounding independent receipt timestamps would turn network jitter into false gaps. Anchor each monotonic source sequence to the first Hub receipt and use actual contact age for warnings. Keep 900 seconds of data in process memory with one view shared by all browsers. A durable time-series store or an agent replay queue would preserve obsolete samples beyond the requested window and add writes. Restart therefore restores the roster with empty charts.

Governs [History](../specification/history/README.md), [Observation window and contact state](../specification/history/window.md) and [admission](../../src/history/window.blood), [freshness](../../src/history/freshness.blood) and [the browser cache](../../src/history/assets/history.js).
