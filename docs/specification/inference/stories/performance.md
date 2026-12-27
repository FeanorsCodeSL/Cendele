# Show throughput, queue, cache and meaningful first-token latency

[Capability](../README.md)

## User Stories

### Read generation, queue, cache and latency

#### RATE-01 — Understand model performance

As the administrator, I want generation speed, waiting requests, cache use and time to first token for each service, so I can tell whether people are waiting longer for replies.

- A service producing 42 tokens per second under two names still shows 42. A separate eligible service producing 26 raises the total to 68.
- I can see how many requests are waiting and how much cache each engine uses.
- I can see how many requests support the first-token estimate. With too few observations, a reset or a gap, I see why an estimate is unavailable.

## Test contract

| Story | Automated | Live |
|---|---|---|
| RATE-01 | [Acceptance tests](../../../../tests/cases/RATE-01.py) | [Live check](../../../../tests/live/RATE-01.py) |
