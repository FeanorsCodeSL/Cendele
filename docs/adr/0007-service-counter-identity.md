# Derive rates within a continuous service run

An alias and a headless worker can describe the same underlying generation stream. Key the stream by reporting machine, endpoint, service generation and engine scope. Count each eligible stream once. Evaluate source order before display time assignment so receipt jitter cannot invalidate an otherwise continuous interval. Require 60 seconds and 20 first tokens for the 95th percentile. A smaller sample has fewer than one observation per five percentage points. Keep the count and derived value with the point. Percentiles from separate populations cannot be averaged, and cache fractions lack a common denominator.

Governs [Inference](../specification/inference/README.md), [Read service performance](../specification/inference/performance.md) and [service series](../../src/inference/series.blood) and [histograms](../../src/inference/histogram.blood).
