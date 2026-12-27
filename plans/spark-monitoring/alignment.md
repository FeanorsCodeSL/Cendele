# Cendelë · Release scope and checks

## Problem & Destination

When a model slows down, the administrator needs to compare what users experience with what each participating Spark was doing at the same second. Open one private browser dashboard, identify the serving model and its workers, and inspect fifteen minutes of synchronized readings without adding collection work for more tabs.

Install the Hub in Docker on TrueNAS or on a monitored Spark. Run one native read-only agent on each of the three Sparks in either case. The [delivery graph](delivery.md) assigns each story to one ticket. [Investigation and evidence](investigation.md) are separate.

## User Stories

### HUB-01 — Open my dashboard

As the administrator, I want to open Cendelë on my private network whether the Hub runs on TrueNAS or on a Spark, so I can monitor all three machines from any browser I trust.

### HUB-02 — Keep the same trusted Hub

As the administrator, I want routine certificate renewal to preserve trusted connections and a change of Hub identity to stop them, so I can tell a renewal from an unexpected replacement.

### PAIR-01 — Connect each Spark once

As the administrator, I want to add each Spark with its own one-use code and see it reconnect after restart, so I can identify the same machine even when it also hosts the Hub.

### LIVE-01 — See the last fifteen minutes

As the administrator, I want a shared fifteen-minute view that refreshes once a second even when I open several tabs, so I can compare changes without extra work on the Sparks.

### LIVE-02 — Distinguish a missing reading from a lost Spark

As the administrator, I want to see a gap when a reading goes missing, a stale warning after three seconds and an offline warning after ten seconds of silence from a Spark, so I can trust the difference between zero and missing data.

### HOST-01 — Locate a hardware bottleneck

As the administrator, I want to compare GPU activity, available shared memory, memory stalls, temperatures, power and network traffic on the three Sparks, so I can see which machine is under pressure.

### FIND-01 — Find running models

As the administrator, I want Cendelë to discover the models on registered Sparks and notice when they change, so I can follow the active workload without maintaining a list.

### GROUP-01 — Confirm uncertain membership

As the administrator, I want clear matches grouped automatically and uncertain workers shown separately for my confirmation, so a shared model is counted once and independent copies stay separate.

### RATE-01 — Understand model performance

As the administrator, I want generation speed, waiting requests, cache use and time to first token for each service, so I can tell whether people are waiting longer for replies.

### VIEW-01 — Follow one slowdown across machines

As the administrator, I want to select a moment on the overview and open any Spark at that same moment on a phone or desktop, so I can compare the slowdown with the machine readings.

### COST-01 — Know the monitoring cost

As the administrator, I want a measured comparison of monitoring overhead with the Hub in either location, so I can choose where to run it without slowing inference.

## Story Verification Matrix

Each row names a deterministic check and a separate live journey. Run commands from the repository root using the [delivery verification contract](delivery.md#verification-contract). Every automated row also requires `python scripts/docs/check_knowledge_base.py` to exit 0. The proposed runners ship with the relevant tickets. The [verification playbook](../../docs/agents/verify.md) owns the delivered commands. Live deployments and real host changes require separate authorization.

| Story ID | Automated Tests (Happy Path + Edge Cases) | Live User-Perspective E2E Check |
|---|---|---|
| `HUB-01` | `python scripts/check.py HUB-01` — On both image architectures, initialize once, sign in, reopen after restart, then sign out. Reject repeat setup, missing or corrupt state, wrong credentials, excessive attempts, foreign origins and forged changes. Protect the dashboard and sign-out, set secure cookies and prevent private caching. Documentation check exits 0. | `python scripts/live.py HUB-01` — Start the container, establish browser trust and sign in. Capture the empty dashboard, restart it, then sign out and verify a protected page asks for sign-in. Repeat on each authorized host and record the architecture. |
| `HUB-02` | `python scripts/check.py HUB-02` — Check automatic and manual renewal with a verified client. Failed renewal warns and keeps a still-valid certificate. At expiry without renewal, with a different issuer, or with the wrong name, the verified connection fails before a password can be sent. Documentation check exits 0. | `python scripts/live.py HUB-02` — In the disposable installation, record the issuer and serving certificate fingerprints, renew, reopen the trusted page and compare them. Replace the test issuer and capture the browser warning without bypassing it. |
| `PAIR-01` | `python scripts/check.py PAIR-01` — Pair three agents. Restart one and renew the Hub certificate. The same three entries return. Race two uses of one code, accept only one, reject a code at expiry and reject a wrong fingerprint before any code leaves the agent. Reject forged reports. Recover a lost reply using a replacement code and revoke the previous credential. Reject malformed, duplicate, superseded, oversized and incompatible reports without refreshing the machine. Exercise a co-located host and an escaped display name. Documentation check exits 0. | `python scripts/live.py PAIR-01` — In Add Spark, issue separate codes, pair three agents, restart one and renew the Hub certificate. Show the same three names with fresh readings. Demonstrate rejection on replay and on a changed Hub identity using test agents. Save a redacted roster. |
| `LIVE-01` | `python scripts/check.py LIVE-01` — Advance a clock through 901 one-second observations. Retain the newest 900, evict the oldest and keep the same collection rate with zero, one and two tabs. Reject duplicate or older reports. Restart with all registrations and settings but empty charts. Vary receipt jitter by less than a second, handle a collision and a slow viewer, and reset an expired or pre-restart cursor. Confirm no telemetry reaches disk. Documentation check exits 0. | `python scripts/live.py LIVE-01` — Open two tabs on the same Spark. Compare their timestamps and the report count over one minute. Watch the oldest point expire after fifteen minutes. Restart the disposable Hub and capture retained names and an initially empty history. |
| `LIVE-02` | `python scripts/check.py LIVE-02` — Use a measured zero, then omit one sensor for 2, 3 and 10 seconds while reports continue. Only the sensor goes stale. Stop all reports for 9 then 10 seconds. Only the latter marks the machine offline. Resume without filling missed seconds. Distinguish a newly paired Spark and a browser losing the Hub from a disconnected Spark. Documentation check exits 0. | `python scripts/live.py LIVE-02` — Pause one test sensor, then pause its agent, then restore both. Capture the three-second and ten-second changes, a still-reporting peer and the gap left after recovery. Interrupt the browser connection separately and capture the Hub warning. |
| `HOST-01` | `python scripts/check.py HOST-01` — Compare known counters with displayed values and units. Count shared memory once. After a network counter reset show a gap. With an unavailable GPU library or denied sensor keep every unaffected reading visible. Never add overlapping network paths. Check a first sample, a slow sensor and the GPU-only power label. Documentation check exits 0. | `python scripts/live.py HOST-01` — Open each machine and compare the readings with independent system readings taken at the same time. Save a side-by-side table, including an unavailable field. Use the actual three GB10 hosts for the hardware claim. |
| `FIND-01` | `python scripts/check.py FIND-01` — Start a serving endpoint, add a second name and replace its model. Show the names under the same service until replacement. When access is denied, a response is malformed, or the service stops, keep hardware visible and suppress unverified names. Test safe labels from metrics alone, restricted bindings, redirects, oversized replies and an inventory refresh without a second metrics read. Documentation check exits 0. | `python scripts/live.py FIND-01` — Run two successive model inventories on a registered test host, then withdraw the endpoint. Capture discovery, replacement and the service warning while that Spark continues to report hardware. Confirm discovery with an authorized running model. |
| `GROUP-01` | `python scripts/check.py GROUP-01` — Match a head and two workers after three consistent observations, then introduce conflicting evidence. Keep uncertain services out of the eligible set for totals. A name or link alone cannot group workers. Earlier observations keep their original group. Test confirmation, dismissal and a stale confirmation after a model change. Preserve valid choices across a Hub restart after fresh evidence. Two deployments with the same name stay distinct. Documentation check exits 0. | `python scripts/live.py GROUP-01` — Inspect one inferred group, introduce an ambiguous test worker and open Review match. Capture separate cards before confirmation, the resulting group, and re-evaluation after switching the model. Compare a confirmed three-machine deployment with its actual participants. |
| `RATE-01` | `python scripts/check.py RATE-01` — Two names on a single 42-token/s source yield 42. A distinct 26-token/s source adds 26 only when included. Compare 19 and 20 first tokens in one minute. Test empty traffic, invalid counters, missing buckets and resets. Show unavailable values instead of spikes. Vary arrival time and engine scope. Check queue counts, cache percentages, an open-ended percentile and recovery after 60 valid seconds following a gap. Documentation check exits 0. | `python scripts/live.py RATE-01` — Send a known stream through the test service, including a slowdown. Compare the screen with its counters and first-token distribution. Capture 19 versus 20 observations and the reset gap. Cross-check an authorized live service independently. |
| `VIEW-01` | `python scripts/check.py VIEW-01` — At 320, 390, 768 and 1,376 pixels select an event, open details and return. Preserve the selected second. Show a gap at that second, never a nearby value. When it ages out, indicate expiry. Test keyboard and touch, long names and lost connectivity. Check no page overflows. Count a confirmed service once and exclude unresolved contributions. Documentation check exits 0. | `python scripts/live.py VIEW-01` — Select a slowdown on the overview, open the second Spark, compare its memory pressure, and return. Save phone and desktop captures showing the same time and a missing reading on the third Spark. Check a disconnected view never appears live. |
| `COST-01` | `python scripts/check.py COST-01` — Produce a report from matched readings with known differences. Include a target miss, a missing baseline and a changed workload. Report the miss, mark incomplete comparisons inconclusive and keep missing measurements distinct from zero. Check each agent and the empty Hub against their targets. Reject fewer than three matched pairs as inconclusive. Documentation check exits 0. | `python scripts/live.py COST-01` — Rehearse the comparison locally. Run matched monitoring-off and monitoring-on trials on authorized hardware for each placement, including multiple tabs and an unreachable Hub. Save the paired inference results, resource totals, missed samples and variation. A local rehearsal alone cannot establish hardware cost. |

## Waves

| Wave | Ready together | Blocked by |
|---|---|---|
| 1 | T1 | None |
| 2 | T2 | T1 |
| 3 | T3, T4, T5 | T2 each |
| 4 | T6, T7 | T3 and T5 each |
| 5 | T8 | T4, T6 and T7 |
| 6 | T9 | T8 |

Start a ticket as soon as its direct blockers pass. T4 can still be active while T6 and T7 run. T1 establishes the secure browser and packaging path. T2 establishes the agent-to-browser contract. Preserve it across the three branches. T8 exercises the integrated path before measurement.

## Review

Antigravity (Gemini 4 Neon, extra-high effort) reviewed the [specification](spec.md), research and delivery graph. The revision lets normal network jitter pass without losing a minute of latency readings. It defines what happens on a failed certificate renewal or lost pairing response, separates worker eligibility from the later calculation of totals and states which tests need physical machines.

The documentation checker passed on the existing tree. Future story checks still need the T1 citation rules. Blood supports a workspace member pattern. Keep that layout. Keep the chosen latency measure unavailable below 20 observations, since substituting a median would change what the chart means. Include transport costs in the measured totals. No change to the agreed release scope was needed.

The administrator approved proceeding directly into implementation. T1 is the initial unblocked ticket. The [delivery graph](delivery.md) lists the evidence required before release.
