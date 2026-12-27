# Registration
[System specification](../README.md)

## What it owns

One-time pairing, permanent machine identities, the native agent service and the authenticated observation and snapshot interfaces.

## How it behaves

The administrator issues a code for a name. The agent checks the server identity before redeeming that code. A session binds increasing readings to the registered Spark. The latest accepted observation drives its card and detail page.

## Where to change it

Use `pairing.blood`, `ingest.blood` and `roster.blood` for Hub flows. Use `main.blood` and `sampler.blood` for agent lifecycle and memory. `contracts.blood` owns the shared wire schema. The platform adapters live under `native/` and the installer and unit under `deploy/agent/`.

## Source and verification

[Source](../../../src/registration/package.blood) · [Product contract](stories/pairing.md) · [Verification playbook](../../agents/verify.md)

## Outcomes to preserve

No listener on the Spark. A code can yield only one credential. Restart or credential replacement preserves the machine ID. Rejected reports never update the reading.

## Surface

| Entry | Result |
|---|---|
| `GET /sparks/new`, `POST /sparks/new` | Issue a pairing code or replace a credential |
| `POST /sparks/cancel` | Withdraw a pending code |
| `GET /sparks/{agentId}` | Open the authenticated detail view |
| `cendele agent pair --hub URL --fingerprint HEX` | Read a code privately and persist the verified identity |
| `cendele agent run` | Start the outbound sampler under the service account |
| `POST /api/v1/pair` | Exchange a valid code for an ID and credential |
| `POST /api/v1/session` | Start a new authenticated report generation |
| `POST /api/v1/reports` | Submit one versioned observation |
| `GET /api/v1/snapshot` | Read the roster as the administrator |
| `cendele:snapshot`, `cendele:disconnected` | Deliver shared browser updates and loss of contact |

## Architectural decisions

- [Bind each Spark to a permanent identity and a short-lived pairing code](../../adr/0002-agent-identity.md)

## Topics

- [Pairing, identity and reporting](pairing.md)
- [Observation reporting and admission](reporting.md): Agent sessions, sampling cadence, payload admission, and backoff.
- [Shared wire, hook, and browser contracts](contracts.md): Wire structs, Blood extension hooks, and shared browser snapshot polling.
- [Product contract](stories/pairing.md)
