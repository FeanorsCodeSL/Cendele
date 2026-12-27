# Keep one selected second across the dashboard

A changing chart under a stationary cursor can put the operator on a different observation after navigation. Carry the visible Hub instance and monotonic slot in the URL (`?at=BOOT.SLOT`), and use that key on every view rather than relying on wall time alone or storing readings in navigation state, because wall time is ambiguous across clock adjustments and Hub restarts. Return to live with an explanation when the selected point leaves the retained interval instead of substituting an adjacent observation, which could place a hardware event before or after a slowdown.

Governs [Overview](../specification/overview/README.md), [Compare a selected second](../specification/overview/timeline.md), [the overview](../../src/overview/page.blood), [Spark detail timeline](../../src/overview/details.blood) and [time selection](../../src/overview/assets/timeline.js).
