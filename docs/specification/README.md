# System specification

What Cendelë does, one capability per folder. A capability's `README.md` says what it owns, how it behaves, where to change it, how it is verified, its entry points and its decisions; each topic in the folder holds one rule or behavior. Terms are in the [glossary](../../GLOSSARY.md) and decisions in the [decision records](../adr/README.md).

## Journeys

This repository has no journeys.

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

## Maps

- [Implementation map](implementation.md): source path → capability.
- [References](references.md): question → material.
- [User stories](stories.md) lists the product contracts.
