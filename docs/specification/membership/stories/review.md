# Review ambiguous workers and preserve valid membership

[Capability](../README.md)

## User Stories

### Confirm workers and resolve uncertain matches

#### GROUP-01 — Confirm uncertain membership

As the administrator, I want clear matches grouped automatically and uncertain workers shown separately for my confirmation, so a shared model is counted once and independent copies stay separate.

- A head and its workers appear together after three matching observations from each side. Independent copies of the same model stay separate.
- If the evidence is incomplete, I can see what is uncertain, confirm a match or keep the machines separate.
- My decision survives a restart after fresh evidence agrees. If the deployment changes while I review it, I see the revised evidence before deciding again.

## Test contract

| Story | Automated | Live |
|---|---|---|
| GROUP-01 | [Acceptance tests](../../../../tests/cases/GROUP-01.py) | [Live check](../../../../tests/live/GROUP-01.py) |
