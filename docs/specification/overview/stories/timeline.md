# Trace one slowdown from desktop or phone

[Capability](../README.md)

## User Stories

### Trace a slowdown on the shared timeline

#### VIEW-01 — Follow one slowdown across machines

As the administrator, I want to select a moment on the overview and open any Spark at that same moment on a phone or desktop, so I can compare the slowdown with the machine readings.

- I can pick a moment with a pointer, touch or the keyboard and compare the same second across all three Sparks.
- If a Spark missed that second, the dashboard shows a gap. It tells me when my selection expires or my browser loses contact.
- I can read the dashboard on a small phone. The dashboard counts a confirmed deployment once and flags incomplete totals.

## Test contract

| Story | Automated | Live |
|---|---|---|
| VIEW-01 | [Acceptance tests](../../../../tests/cases/VIEW-01.py) | [Live check](../../../../tests/live/VIEW-01.py) |
