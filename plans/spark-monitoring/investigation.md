# Investigation: Cendelë for three DGX Sparks

## Destination

Open a browser and see whether one distributed model is keeping up, which Spark is under pressure and where readings went missing during the last 15 minutes. Run the same dashboard on TrueNAS or on a Spark that also reports its own measurements.

## Decisions-so-far

- **Name and platform.** Display Cendelë to people and use `cendele` for commands. Use Blood wherever practical. Reserve external libraries for capabilities such as established TLS and NVIDIA access.
- **Placement.** Install a native read-only agent on each Spark. Direct host counter access avoids GPU and host mounts in an agent container. Run the Hub in Docker on TrueNAS (Linux amd64) or a Spark (Linux arm64). A monitored Hub host runs the same native agent as its peers. Browsers contact only the Hub.
- **Overview.** Combine service generation throughput, latency, request queue and cache use with each Spark’s GPU activity, available unified memory, memory pressure, temperatures, power and network traffic. A phone-friendly overview and individual Spark pages share a 15-minute time axis. Show stale readings and offline nodes with on-screen warnings.
- **Discovery.** Detect models and infer worker membership automatically on registered machines. Present uncertain matches to the administrator for confirmation. Until confirmed, keep those machines visible separately and exclude ambiguous contributions from cluster totals. Avoid a mandatory launch integration. Count a service once regardless of how many workers or aliases it has. Distinct deployments can serve identical names.
- **Retention.** Sample once per second independently of browser count. Keep the latest 900 seconds only in Hub RAM. Persistent identity and settings survive restart. Graphs start empty. Longer retention and telemetry disk writes cost more than the chosen live view warrants.
- **Disconnections.** Drop missed samples. Leave gaps on disconnection and send the newest reading on reconnection. No backlog. A missing measurement must never appear as an observed zero. A missing service must not hide valid machine telemetry.
- **Freshness.** Mark a reading stale after three seconds without an update. Mark a Spark offline after ten seconds without a report from its agent. A failed sensor alone cannot take a reporting Spark offline. Resume current values when fresh reports return. This separates brief delays from lost connections.
- **Latency.** Summarize time to first token over the trailing minute of requests. With insufficient observations, show latency as unavailable. Keep the 15-minute chart separate from the one-minute calculation window.
- **Access.** Agents start outbound encrypted connections on a private network. One administrator issues a single-use pairing code per machine. An agent has no inbound listener or remote command surface.
- **Trust.** The Hub manages a private certificate using established TLS libraries, so installation does not depend on an existing reverse proxy. Pair each agent against a verified Hub certificate fingerprint. A mismatch stops pairing before the code is sent. Browsers must trust the Hub certificate. Include that trust step in first-run instructions for either placement.
- **Resource targets.** Aim for <10 MiB resident memory, <0.5% of one CPU core and <5 KiB/s per agent, with a <30 MiB base Hub. Report actual resource use including driver and TLS libraries. Prioritize negligible inference impact over arbitrary release cutoffs. Include auxiliary containers in deployment totals.

## Open decisions

No blocking product decisions remain. The specification should define a testable minimum request count for the latency summary and cover pairing failures, certificate renewal and changes to confirmed cluster membership.

## Exploration & Evidence

This is a new local repository with no existing application or external ticket. The starting references were [sparkDash](https://github.com/MiaAI-Lab/sparkDash/blob/main/CODEBASE.md) for DGX monitoring and [Beszel](https://beszel.dev/guide/what-is-beszel) for Hub and agent separation.

| Question | Finding |
|---|---|
| Can Blood target the relevant machines? | [Platform research](blood-platform.md) and [local experiments](prototype-evidence.md) cover native Linux builds, ARM64 emulation, C integration and browser output. [TrueNAS custom apps](https://apps.truenas.com/managing-apps/installing-custom-apps/) accept Docker Compose YAML. No TrueNAS installation was attempted. |
| Can the agent be small? | The x86-64 sampler used 2,068 KiB RSS. The same sampler sending HTTPS used 7,636 KiB with a constrained OpenSSL experiment and 12,300 KiB with stock libcurl. These are partial probes. GPU, discovery and inference impact remain unmeasured. |
| What do the numbers mean? | [Spark telemetry](spark-telemetry.md) covers shared memory, independent sensor capability checks, pressure stalls, port mapping, vLLM and paired overhead measurements. |
| Can Cendelë infer a cluster automatically? | [Discovery research](auto-discovery.md) identifies evidence and uncertainty. A [four-case aggregation probe](prototype-evidence.md#counting-one-generation-counter-once) distinguished two aliases from two deployments given known source identities. Names alone cannot establish membership. Headless workers may expose no HTTP endpoint. Never require secrets, privileged Docker access or network-wide probing. |
| What happens during a gap? | In a [simulated day](prototype-evidence.md#rolling-history) with a ten-second interruption on one Spark the last window held 900, 890 and 900 valid observations. |
| How does the screen read? | The [desktop](overview-1376.png) and [phone](overview-390.png) previews use synthetic readings. Blood rendered HTML and SVG. Chromium checked layouts from 320 to 1,376 pixels wide. |

### Validation still required

Exercise both Hub placements on real hardware. Check GB10 field availability and permissions, automatic membership and model changes, paired-agent identity, browser trust and the effect on inference. Verify that loss of a single sensor and loss of the agent trigger different warnings at the selected thresholds. The probes do not establish these results.

## Out of scope

The first release excludes Windows agents and monitoring TrueNAS itself. TrueNAS is a Hub placement. Remote commands, model or cluster control, external notifications, multi-user access, telemetry archives and offline replay are excluded. This investigation changes no deployments and contains no production implementation.
