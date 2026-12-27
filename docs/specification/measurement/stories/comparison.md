# Compare the cost of the two deployments

[Capability](../README.md)

## User Stories

### Measurement of monitoring overhead

#### COST-01 — Know the monitoring cost

As the administrator, I want a measured comparison of monitoring overhead with the Hub in either location, so I can choose where to run it without slowing inference.

- I can compare the same work with monitoring off and on, see the variation between runs and tell which Hub location each result describes.
- The report shows the cost of each Spark, the Hub, supporting containers and browser separately, including missed readings.
- I can see when one agent or the empty Hub exceeds a target. I can still read the measured change in generation speed and first-token latency.
- A missing baseline, changed workload or fewer than three matching pairs leaves the comparison inconclusive. An unmeasured value stays unknown.

## Test contract

| Story | Automated | Live |
|---|---|---|
| COST-01 | [Acceptance tests](../../../../tests/cases/COST-01.py) | [Live check](../../../../tests/live/COST-01.py) |
