# Discovery
[System specification](../README.md)

## What it owns

Local vLLM inventory, metrics parsing, service generations, observed coordination peers and the service list.

## How it behaves

An agent reads only locally allowed vLLM endpoints. One metrics response provides both discovery labels and typed counters. Each tick checks known workers and connections directly. Periodic inventories discover additional participants. Missing services never suppress hardware data.

## Where to change it

Use `local.blood` for local binding and peer selection, `inventory.blood` for inventory identity, `metrics.blood` for names and series, and `panel.blood` for display. Native adapters live under `src/discovery/native/`.

## Source and verification

[Source](../../../src/discovery/package.blood) · [Product contract](stories/models.md) · [Verification playbook](../../agents/verify.md)

## Outcomes to preserve

The agent never follows redirects, probes a peer or requires credentials for inference. Previous connection and worker identities are lookup hints. Only live evidence is reported. Aliases do not create extra services. Inventory failures cannot erase valid information from an independently permitted metrics response.

## Surface

| Entry | Result |
|---|---|
| `/etc/cendele/agent.json` | Add local bindings or change the coordination port at startup |
| Local `GET /metrics` and `GET /v1/models` | Read permitted counters and model names |
| `Observation.services`, `addresses`, `peers` | Carry typed evidence to the Hub |
| Overview and Spark detail | Show discovered services, model names and availability |

## Architectural decisions

- [Discover serving endpoints from bounded local evidence](../../adr/0005-bounded-local-discovery.md)
- [Link the agent with an HTTP-only libcurl build](../../adr/0010-agent-http-dependencies.md)

## Topics

- [Local models and metrics](models.md)
- [Coordination peer and worker checks](peers.md): Interface addresses, netlink socket inspection, and local worker process detection.
- [Product contract](stories/models.md)
