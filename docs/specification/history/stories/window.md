# Keep an honest rolling timeline through outages

[Capability](../README.md)

## User Stories

### Inspect history and identify missing readings

#### LIVE-01 — See the last fifteen minutes

As the administrator, I want a shared fifteen-minute view that refreshes once a second even when I open several tabs, so I can compare changes without extra work on the Sparks.

- My tabs see the same readings for the latest fifteen minutes. More tabs do not cause more reports.
- A slow tab can recover. A restart keeps my registered Sparks but clears the graphs.
- A missed report leaves a blank second. A brief change in network delay does not discard an otherwise complete sequence.

#### LIVE-02 — Distinguish a missing reading from a lost Spark

As the administrator, I want to see a gap when a reading goes missing, a stale warning after three seconds and an offline warning after ten seconds of silence from a Spark, so I can trust the difference between zero and missing data.

- A missing reading leaves a gap. Three seconds after its last valid reading I see a stale warning and its age.
- A Spark with a failing sensor can keep reporting. Ten seconds without any report marks that Spark offline.
- When my browser loses contact with the Hub, I see a separate warning. Reconnecting never turns missing data into a zero.

## Test contract

| Story | Automated | Live |
|---|---|---|
| LIVE-01 | [Acceptance tests](../../../../tests/cases/LIVE-01.py) | [Live check](../../../../tests/live/LIVE-01.py) |
| LIVE-02 | [Acceptance tests](../../../../tests/cases/LIVE-02.py) | [Live check](../../../../tests/live/LIVE-02.py) |
