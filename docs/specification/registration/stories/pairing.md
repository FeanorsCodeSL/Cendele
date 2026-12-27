# Pair one real host and see its first reading

[Capability](../README.md)

## User Stories

### Register a Spark and see its first reading

#### PAIR-01 — Connect each Spark once

As the administrator, I want to add each Spark with its own one-use code and see it reconnect after restart, so I can identify the same machine even when it also hosts the Hub.

- A separate code for each Spark adds three named machines, including one running the Hub. I can open a machine and see its available memory.
- A mistyped fingerprint stops pairing before my code leaves the Spark. Expired and used codes fail.
- Replacing a lost credential keeps the same machine and stops the old credential from sending readings.
- A restarted agent reconnects after a routine certificate renewal. Invalid readings cannot replace a good one.

## Test contract

| Story | Automated | Live |
|---|---|---|
| PAIR-01 | [Acceptance tests](../../../../tests/cases/PAIR-01.py) | [Live check](../../../../tests/live/PAIR-01.py) |
