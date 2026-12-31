# System specification

What Cendelë does, one capability per folder. A capability's `README.md` says what it owns, how it behaves, where to change it, how it is verified, its entry points and its decisions; each topic in the folder holds one rule or behavior. Terms are in the [glossary](../../GLOSSARY.md) and decisions in the [decision records](../adr/README.md).

## Journeys

1. [Start a private Hub](access/hub.md) and [pair each Spark](registration/pairing.md).
2. [Identify a local model](discovery/models.md), [match](membership/matching.md) and [review its workers](membership/review.md).
3. [Select a slowdown](overview/timeline.md) and compare [inference rates](inference/performance.md) with [hardware readings](hardware/readings.md). Check [missing readings](history/freshness.md) before drawing conclusions.

## Capabilities

| Capability | Owns |
|---|---|
| [Access](access/README.md) | Private Hub state, local issuer, TLS renewal, administrator sign-in, session cookies, and the protected page shell |
| [Engineering](engineering/README.md) | Repository conventions, single-role Blood build staging, deterministic and live verification harnesses, and the documentation checker |
| [Registration](registration/README.md) | One-time Spark pairing, permanent machine identities, the native agent lifecycle, observation admission, shared wire and hook contracts, and browser snapshot polling |
| [Hardware](hardware/README.md) | Bounded Linux memory pressure, thermal, GPU, and network collectors and per-Spark hardware presentation |
| [History](history/README.md) | Volatile 900-second Hub receipt-time window, cursor-paginated snapshots, contact and sensor freshness tracking, and the browser history cache |
| [Discovery](discovery/README.md) | Engine processes and addresses, identity before reading, safe local reads of every supported engine, service generations, safe model naming, and coordination-peer diagnostics |
| [Inference](inference/README.md) | Per-engine throughput, queue depth, KV cache occupancy, 60-second first-token P95 latency estimation, eligible cluster totals, and browser performance cards |
| [Membership](membership/README.md) | Corroborated worker grouping, three-tick streaks, competing-endpoint detection, administrator match review, and persisted match choices |
| [Overview](overview/README.md) | Synchronized 15-minute overview and Spark detail timeline, URL selection state, responsive navigation, and disconnect and expiry presentation |
| [Measurement](measurement/README.md) | Offline matched-trial comparison CLI (`cendele measure compare`), resource target checks, and physical-hardware collection procedure |

## Maps

- [Implementation map](implementation.md): source path → capability.
- [References](references.md): question → material.
- [User stories](stories.md): the product contracts, one per feature.
