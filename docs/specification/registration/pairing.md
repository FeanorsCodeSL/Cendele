# Pairing, identity and reporting
[Registration](README.md) · [System specification](../README.md)

The [identity decision](../../adr/0002-agent-identity.md) governs these flows. See the [operator guide](../../../README.md) for deployment.

## Registration

1. An authenticated administrator submits the display name to `/sparks/new`. The roster holds up to 32 entries including pending codes. Names contain 1–96 printable characters after trimming and are unique under SQLite NOCASE. Pairing yields a random one-use code and the 64-hex-digit issuer fingerprint. The code expires at ten minutes. The Hub stores a verifier and supports cancellation.
2. The non-root process in `src/registration/main.blood` verifies the issuer from the TLS chain against the fingerprint and requires the expected hostname and a valid chain. It sends `{"code":"…"}` only over the verified connection. Success returns HTTP 201 and an ID and bearer credential. Invalid, used or expired codes return 401. The login and pairing rate limits apply separately.
3. `/var/lib/cendele/agent.json` holds the private URL, fingerprint, ID and credential. The file is owned by the service user with mode 0600 under a 0700 directory. The Hub retains its agent records in `hub.db`. Replacement consumes a fresh code against the existing ID. An interrupted exchange can be recovered by replacing the credential.

## Observation admission

1. The agent sends `{}` and its bearer credential to `/api/v1/session`. HTTP 201 returns a new generation. The agent reads total and available bytes from one `/proc/meminfo` read each second and submits a version 1 [Observation](../../../src/registration/contracts.blood). The sequence increases per report. The monotonic tick increases by elapsed sampling intervals. The timestamp is Unix seconds.
2. The Hub verifies the credential, version, generation, sequence, tick and field ranges. It drops unknown optional fields on re-encoding. HTTP 204 records the sanitized observation in volatile storage. Only admitted observations reach `report_admitted`. The [history window](../history/window.md) assigns the latest observation a slot and clears that copy on eviction without resetting session replay protection. Agent credentials and generation IDs have separate lifetimes.
3. Bad payloads return 400, invalid authentication 401, a stale generation or sequence 409, bodies above 64 KiB 413 and an incompatible version 422. A missing session requires a fresh handshake. A duplicate never rotates the session. A rejected credential requires pairing. Network failures back off for 1, 2 and then 4 seconds. No old readings are queued.

## Shared contracts

- The Collector hooks in [the agent registry](../../../src/registration/registry.blood) initialize, begin collection and enrich each `Observation` before encoding. The deadline is a monotonic time in nanoseconds.
- `Measurement` uses bytes for memory, percent for GPU and pressure, watts for GPU power, Celsius for temperatures and bytes per second for network paths. Missing values are absent. A measured zero is retained. The `SeriesKey` is the agent ID, field name and optional port or service, generation and engine scope.
- `ServiceEvidence` carries a canonical endpoint, run generation, safe names, availability and disjoint engines. Counters use cumulative counts, cache uses a fraction, and histogram bounds use seconds with a null upper limit for infinity. An agent can supply up to 32 interface addresses in `addresses`. Peer evidence contains local and remote IP and port pairs plus a worker flag. A report permits eight services with up to 16 engines and 128 buckets per engine, 32 paths and 32 peer socket observations, all within the body limit.
- The History hook `report_admitted(id, observation)` runs after successful admission. The Projector hook `snapshot_view(latest, query)` extends a `Snapshot` of agents with ID, name and nullable latest observation. The base implementation returns the latest snapshot. The Panel hooks `overview_panels` and `detail_panels` supply server-rendered fragments. [The registry](../../../src/access/registry.blood) declares the extension points.
- [The browser reader](../../../src/registration/assets/snapshot.js) shares one snapshot request per second across panels, allows at most one outstanding request and publishes the full parsed response as the event detail. `window.cendele.seriesValue` formats known fields and distinguishes missing data from zero. The reader resumes with a fresh snapshot after disconnection. When a new Spark pairs while the overview is open, a changed roster triggers a reload at the same URL to include its server-rendered card.
