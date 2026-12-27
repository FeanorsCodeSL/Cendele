# Read service performance
[Inference](README.md) · [System specification](../README.md)

The [counter identity decision](../../adr/0007-service-counter-identity.md) applies to [discovered engine counters](../discovery/models.md). Each [history point](../history/window.md) holds the derived results from its own source interval.

## Calculate service readings

1. Key an engine within one reporting machine, endpoint and service generation. Use the generation counter increase over consecutive source ticks. A first observation, reversal, changed identity or interrupted sequence cannot establish a rate.
2. Show waiting requests as a count. Multiply a cache fraction in the range 0–1 by 100. Keep percentages and latency separate for different engine scopes.
3. Sum rates and queues only across eligible disjoint sources. With no membership provider expose only per-service readings. An unresolved contribution leaves the total incomplete. No readings and a measured zero are distinct.

## Estimate first-token delay

1. Require one uninterrupted minute of compatible cumulative bucket and count observations, including the starting baseline. Validate continuity in source order before assigning a display slot.
2. Subtract the starting counters. Show the observation count when known. Require at least 20 first tokens. Use the bucket containing 95% of the observations and interpolate within its finite bounds. Convert seconds to milliseconds.
3. Withhold an estimate if it lands in the open-ended bucket, if any increment is inconsistent, or until a complete interval follows a gap. Preserve valid generation data independently.

## Snapshot fields

Each point's `inference` array and the current `inference.services` contain rows keyed by agent `id`, `endpoint` and `generation`. A row supplies `tokens_per_second`, `waiting`, `partial` and an `engines` array. Engine fields are `scope`, `tokens_per_second`, `waiting`, `cache_pct`, `first_count` and `p95_ms`. Missing measurements are JSON null. `first_count` is the count in the one-minute window. `inference.totals` is null without a membership provider. Otherwise it carries `tokens_per_second`, `waiting` and `partial`.
