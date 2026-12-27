# System specification

What Cendelë does, one capability per folder. A capability's `README.md` says what it owns, how it behaves, where to change it, how it is verified, its entry points and its decisions; each topic in the folder holds one rule or behavior. Terms are in the [glossary](../../GLOSSARY.md) and decisions in the [decision records](../adr/README.md).

## Journeys

1. [Start a private Hub](access/hub.md) and [pair each Spark](registration/pairing.md).
2. [Identify a local model](discovery/models.md) and [review its workers](membership/review.md).
3. [Select a slowdown](overview/timeline.md) and compare [inference rates](inference/performance.md) with [hardware readings](hardware/readings.md). Check [missing readings](history/window.md) before drawing conclusions.

## Capabilities

| Capability | Owns |
|---|---|
| [Access](access/README.md) | Private Hub setup, trust, sign-in and the protected overview |
| [Engineering](engineering/README.md) | The conventions and the rules to read for each kind of change |
| [Registration](registration/README.md) | Register a Spark and see its first reading |
| [Hardware](hardware/README.md) | Read Spark hardware and link traffic |
| [History](history/README.md) | Inspect history and identify missing readings |
| [Discovery](discovery/README.md) | Discover local vLLM services and model changes |
| [Inference](inference/README.md) | Read generation, queue, cache and latency |
| [Membership](membership/README.md) | Confirm workers and resolve uncertain matches |
| [Overview](overview/README.md) | Trace a slowdown on the shared timeline |
| [Measurement](measurement/README.md) | Measurement of monitoring overhead |

## Maps

- [Implementation map](implementation.md): source path → capability.
- [References](references.md): question → material.
- [User stories](stories.md) lists the product contracts.
