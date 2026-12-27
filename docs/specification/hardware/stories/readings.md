# Read each Spark’s hardware without double-counting memory

[Capability](../README.md)

## User Stories

### Read Spark hardware and link traffic

#### HOST-01 — Locate a hardware bottleneck

As the administrator, I want to compare GPU activity, available shared memory, memory stalls, temperatures, power and network traffic on the three Sparks, so I can see which machine is under pressure.

- I can compare GPU activity, available and total memory, stalls, power and temperatures. I see which power reading comes from the GPU.
- I can distinguish Ethernet from each RDMA port. A first reading or a reset leaves a gap in its transfer rate.
- When a sensor is missing or slow, I can still see the other readings.

## Test contract

| Story | Automated | Live |
|---|---|---|
| HOST-01 | [Acceptance tests](../../../../tests/cases/HOST-01.py) | [Live check](../../../../tests/live/HOST-01.py) |
