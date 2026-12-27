# Discover locally served vLLM models without host administration

[Capability](../README.md)

## User Stories

### Discover local vLLM services and model changes

#### FIND-01 — Find running models

As the administrator, I want Cendelë to discover the models on registered Sparks and notice when they change, so I can follow the active workload without maintaining a list.

- A model appears without entering its name. Multiple names on the same service stay together.
- Replacing the model changes the visible inventory. A stopped service is marked unavailable while machine readings continue.
- An inaccessible or malformed response cannot display an unverified name or trigger requests to another machine.

## Test contract

| Story | Automated | Live |
|---|---|---|
| FIND-01 | [Acceptance tests](../../../../tests/cases/FIND-01.py) | [Live check](../../../../tests/live/FIND-01.py) |
