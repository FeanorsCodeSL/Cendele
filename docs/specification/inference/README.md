# Inference
[System specification](../README.md)

## What it owns

Per-engine throughput, queue depth, cache occupancy, first-token delay estimates and eligible service totals.

## How it behaves

A generation counter and a histogram describe the same service run. The Hub derives rates and estimates from consecutive source ticks and retains the result with each point. Waiting requests and cache use are gauges.

## Where to change it

Change scope and counter handling in `series.blood`, percentile calculation in `histogram.blood` and the browser surface in `panel.blood`.

## Source and verification

[Source](../../../src/inference/package.blood) · [Product contract](stories/performance.md) · [Verification playbook](../../agents/verify.md)

## Outcomes to preserve

Aliases and workers do not multiply generation rates. Invalid intervals remain gaps. A missing latency estimate leaves independent readings visible.

## Surface

| Entry | Result |
|---|---|
| `GET /api/v1/snapshot` | Deliver current and historical service metrics in the shared response |
| Dashboard | Show per-service values, sample counts and coverage |

## Architectural decisions

- [Derive rates within a continuous service run](../../adr/0007-service-counter-identity.md)

## Topics

- [Read service performance](performance.md)
- [Inference browser panel](panel.md): Overview and Spark detail cards, sparklines, and missing or insufficient data display.
- [Product contract](stories/performance.md)
