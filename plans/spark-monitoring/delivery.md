# Cendelë · Delivery graph

Approved local effort for the [specification](spec.md). The [tracker guide](../../docs/agents/issue-tracker.md) governs local tickets under `issues/` while this repository has no remote.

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

## Verification contract

All paths are relative to the repository root. This is a new repository. Every command beyond the existing documentation check is a delivery requirement. The T1 runners use Python 3.11+, Git and Docker with the pinned Blood build environment inside Linux containers. The harness must find new checks by story ID instead of maintaining a shared list. Keep the runner portable from PowerShell and Linux. A missing test, unbuilt feature or missing artifact fails its check.

- **Gate 1.** `python scripts/check.py ID` builds the applicable binaries, runs `blood check` and `blood test` on the selected workspace packages, executes the named deterministic case suite through public interfaces and checks story citations. Use the `STORY:ID` string in tests with a capture group for the ID. Include web and CLI failures, real serialized input and injected clocks for boundary cases. Run the knowledge base checker explicitly as listed on each ticket. `python scripts/check.py all` runs all delivered cases before integration close-out. T1 documents its command discovery and how to run each test by name.
- **Gate 2.** `python scripts/live.py ID` starts the built Hub with disposable storage on loopback, plus any required real agents. Drive the HTTPS browser journey in Chromium using a private test trust store. For reproducible stimulus, supply isolated local sensor and model fixtures at the collection boundary. Never enable fixture routes in production. Run COST-01 against the real comparison command and local trial inputs. Exercise actual time for the live window, capture the row’s artifacts in an isolated output directory, redact all credentials, and tear down only resources the runner created. Rehearsals use local containers and a Linux test build of the same agent. Report the architecture and every substituted input.
- **Hardware evidence.** The live column in the [matrix](spec.md#story-verification-matrix) is mandatory in full. Until specifically authorized, run only disposable checks, record hardware-only clauses as pending and keep affected tickets unverified for those claims. Never run a live deployment, touch a remote host or start a full Tengwar sweep on the strength of spec approval. For authorized placement checks, install the same release through Docker Compose on TrueNAS amd64 and on one Spark arm64. Verify the three native agent identities, including the co-located machine. Record the build and architecture, never private endpoints or pairing material.
- **Matched measurements.** Use at least three paired repetitions per placement and scenario, alternating order with the same model, workload, hardware, prompt mix and warm-up. Measure idle and steady inference, with zero and two browser tabs, then a loss of Hub connectivity. Include a full window and a reconnect. For each trial record elapsed time, sample count, peak and steady RSS including libraries, CPU time divided by wall time in one-core units, network bytes per second in both directions including transport, disk writes, container totals, browser use, generation and latency. Measure empty Hub separately. Compare against paired monitoring-off runs, report each delta and range. Never treat a missing baseline as a pass.

## Ownership and documentation

Each ticket owns the named feature files and its tests. T1 supplies a build-time composition mechanism that discovers checked-in feature packages under `src/*` and orders dependencies deterministically. T2 defines the bounded versioned extension interfaces and provides neutral empty defaults. No runtime plug-in loading. Feature packages register through their own manifests. A ticket must build with its blockers alone. In particular neither T6 nor T7 imports its sibling. Keep unrelated lockfile changes out of parallel tickets.

Apply [review triggers](../../docs/DOCUMENTATION_GOVERNANCE.md#review-triggers) in each branch. The file lists below are mandatory for their owner. In each capability README cover What it owns, How it behaves, Where to change it, Source and verification, Outcomes to preserve, Surface, Architectural decisions and Topics. Each contract contains its story IDs, observable acceptance criteria and a Test contract mapping criteria to tests. Each decision record states the choice and links its governing capability, topic and code. Product contracts and tests land in the same ticket. Preserve the active-only decision index.

Concurrent edits to the shared specification index, maps, decision and story indexes, verification playbook and glossary must add only the named section or keyed row. Integration combines the required rows by capability or ID, then reruns the checker. The navigation map names the source and proving tests. Update the playbook with exact runnable setup, scenario, teardown and hardware boundaries for each delivered slice. Treat the two new trigger rows specified on T1 and T9 as part of those tickets.

## Tickets

### T1 — Open a trusted private dashboard

Deliver an administrator from local setup to an authenticated empty dashboard, renewal and sign-out. Initialize the trust volume before serving, protect the key and support renewal without changing issuer. Set the Hub name from the installation command. Reject unknown origins and unauthenticated data requests. Supply the two-architecture image definition, reproducible test build, local console and browser harness.

- Mapped User Stories — HUB-01, HUB-02
- Blocked by: none
- Own `workspace.blood`, `src/access/package.blood`, `src/access/main.blood`, `src/access/trust.blood`, `src/access/session.blood`, `src/access/dashboard.blood`, `src/access/assets/base.css`, `deploy/hub/Dockerfile`, `deploy/hub/compose.yaml`, `scripts/check.py`, `scripts/live.py`, `scripts/build.py`, `scripts/harness.py`, `src/access/native/**`, `src/access/assets/**`, `tests/support/**`, `tests/cases/HUB-01.py` and `tests/live/HUB-01.py`, `tests/cases/HUB-02.py` and `tests/live/HUB-02.py`.
- Contract — Define `cendele hub init`, `cendele hub renew`, `cendele hub serve`, `/login`, `POST /logout` and `/`. Ship the first usable HTTPS image, a persisted single-admin verifier, a protected empty view, and a feature registry for independently built route and view providers. The IPv4/IPv6 address or DNS name must match the certificate. No second administrator or default login. Use a native OpenSSL/libevent adapter. Provide restricted state storage, asset registration, protected route extensions and deterministic build composition per executable. Hub, agent and measurement each ship as cendele in their own environments. Pin Blood v0.0.24 and validate both Linux archives. Require Docker with arm64 emulation on x86 hosts. Lock any added package dependencies.

#### Verification

- HUB-01 Gate 1 — `python scripts/check.py HUB-01`. On both image architectures, initialize once, sign in, reopen after restart, then sign out. Reject repeat setup, missing or corrupt state, wrong credentials, excessive attempts, foreign origins and forged changes. Protect the dashboard and sign-out, set secure cookies and prevent private caching.
- HUB-01 Gate 2 — `python scripts/live.py HUB-01`. Start the container, establish browser trust and sign in. Capture the empty dashboard, restart it, then sign out and verify a protected page asks for sign-in. Repeat on each authorized host and record the architecture.
- HUB-02 Gate 1 — `python scripts/check.py HUB-02`. Check automatic and manual renewal with a verified client. Failed renewal warns and keeps a still-valid certificate. At expiry without renewal, with a different issuer, or with the wrong name, the verified connection fails before a password can be sent.
- HUB-02 Gate 2 — `python scripts/live.py HUB-02`. In the disposable installation, record the issuer and serving certificate fingerprints, renew, reopen the trusted page and compare them. Replace the test issuer and capture the browser warning without bypassing it.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](#verification-contract) and attach the observations to the ticket.

#### Documents to update

- `docs/specification/access/README.md` and `docs/specification/access/hub.md` for the behavior and public surface above.
- `docs/specification/access/stories/hub.md` for HUB-01, HUB-02 and `docs/specification/stories.md` for its index row.
- `docs/adr/0001-local-hub-trust.md` and `docs/adr/README.md` for the access decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for access and `src/access/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for HUB-01, HUB-02.
- `README.md` (installation, browser trust and sign-in), `docs/knowledge-base.json` (enable story citation checks for delivered tests), `docs/specification/engineering/README.md` (build and verification rules), `docs/specification/references.md` (pinned toolchain and trust references), `docs/DOCUMENTATION_GOVERNANCE.md` (add a trigger mapping packaging and private trust changes to setup instructions and verification). `GLOSSARY.md` (issuer and session).

### T2 — Pair one real host and see its first reading

Implement Add Spark, the native service and its outbound registration. Show one current available-memory observation per paired host. Keep a single latest snapshot at this stage. Bind authenticated generations and sequence numbers to stable machine identities. Persist names and credentials across restarts. Handle lost replies and credential replacement.

- Mapped User Stories — PAIR-01
- Blocked by: T1
- Own `src/registration/package.blood`, `src/registration/main.blood`, `src/registration/pairing.blood`, `src/registration/ingest.blood`, `src/registration/roster.blood`, `src/registration/sampler.blood`, `deploy/agent/cendele-agent.service`, `deploy/agent/install.sh`, `src/registration/native/**`, `src/registration/assets/**`, `deploy/agent/**`, `tests/support/agents.py`, `tests/cases/PAIR-01.py` and `tests/live/PAIR-01.py`.
- Contract — Provide `cendele agent pair`, `cendele agent run`, Add Spark, `POST /api/v1/pair`, `/api/v1/session`, `/api/v1/reports` and the initial `GET /api/v1/snapshot`. Publish the shared `Observation`, `Measurement`, `ServiceEvidence`, `SeriesKey`, `Snapshot`, `Collector`, `History`, `Projector` and `Panel` contracts, an authenticated observation stream and a generic series renderer. Freeze field and unit registries, optional feature registration and bounded payload fixtures before parallel work. No live host installation from a test runner. Provide the detail shell at `/sparks/{agentId}`. Read both memory fields together. Use native libcurl for authenticated uploads and define the local configuration schema and service permissions.

#### Verification

- PAIR-01 Gate 1 — `python scripts/check.py PAIR-01`. Pair three agents. Restart one and renew the Hub certificate. The same three entries return. Race two uses of one code, accept only one, reject a code at expiry and reject a wrong fingerprint before any code leaves the agent. Reject forged reports. Recover a lost reply using a replacement code and revoke the previous credential. Reject malformed, duplicate, superseded, oversized and incompatible reports without refreshing the machine. Exercise a co-located host and an escaped display name.
- PAIR-01 Gate 2 — `python scripts/live.py PAIR-01`. In Add Spark, issue separate codes, pair three agents, restart one and renew the Hub certificate. Show the same three names with fresh readings. Demonstrate rejection on replay and on a changed Hub identity using test agents. Save a redacted roster.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](#verification-contract) and attach the observations to the ticket.

#### Documents to update

- `docs/specification/registration/README.md` and `docs/specification/registration/pairing.md` for the behavior and public surface above.
- `docs/specification/registration/stories/pairing.md` for PAIR-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0002-agent-identity.md` and `docs/adr/README.md` for the registration decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for registration and `src/registration/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for PAIR-01.
- `README.md` (agent installation, pairing and recovery), `GLOSSARY.md` (pairing code, agent identity).

### T3 — Keep an honest rolling timeline through outages

Render memory history and status from admitted observations. Expire by elapsed Hub time even when nobody watches. Add gap-preserving history, cursor recovery, offline detection and browser disconnect warnings. Keep registration on restart. Bound slow-consumer work and refuse delayed generations.

- Mapped User Stories — LIVE-01, LIVE-02
- Blocked by: T2
- Own `src/history/package.blood`, `src/history/window.blood`, `src/history/freshness.blood`, `src/history/snapshot.blood`, `src/history/assets/history.js`, `tests/cases/LIVE-01.py` and `tests/live/LIVE-01.py`, `tests/cases/LIVE-02.py` and `tests/live/LIVE-02.py`.
- Contract — Implement `History` and the cursor extension of `GET /api/v1/snapshot` via the registered provider. Expose read-only series windows and freshness for every `SeriesKey`, a selected-second lookup and a reset event on cursor invalidation. Retain the latest-only response for first contact. The deterministic clock is injected only in test builds. Define browser selection events and an extension for derived series computed on admission, including a bounded 60-interval working window per service.

#### Verification

- LIVE-01 Gate 1 — `python scripts/check.py LIVE-01`. Advance a clock through 901 one-second observations. Retain the newest 900, evict the oldest and keep the same collection rate with zero, one and two tabs. Reject duplicate or older reports. Restart with all registrations and settings but empty charts. Vary receipt jitter by less than a second, handle a collision and a slow viewer, and reset an expired or pre-restart cursor. Confirm no telemetry reaches disk.
- LIVE-01 Gate 2 — `python scripts/live.py LIVE-01`. Open two tabs on the same Spark. Compare their timestamps and the report count over one minute. Watch the oldest point expire after fifteen minutes. Restart the disposable Hub and capture retained names and an initially empty history.
- LIVE-02 Gate 1 — `python scripts/check.py LIVE-02`. Use a measured zero, then omit one sensor for 2, 3 and 10 seconds while reports continue. Only the sensor goes stale. Stop all reports for 9 then 10 seconds. Only the latter marks the machine offline. Resume without filling missed seconds. Distinguish a newly paired Spark and a browser losing the Hub from a disconnected Spark.
- LIVE-02 Gate 2 — `python scripts/live.py LIVE-02`. Pause one test sensor, then pause its agent, then restore both. Capture the three-second and ten-second changes, a still-reporting peer and the gap left after recovery. Interrupt the browser connection separately and capture the Hub warning.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](#verification-contract) and attach the observations to the ticket.

#### Documents to update

- `docs/specification/history/README.md` and `docs/specification/history/window.md` for the behavior and public surface above.
- `docs/specification/history/stories/window.md` for LIVE-01, LIVE-02 and `docs/specification/stories.md` for its index row.
- `docs/adr/0003-receipt-time-window.md` and `docs/adr/README.md` for the history decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for history and `src/history/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for LIVE-01, LIVE-02.
- `GLOSSARY.md` (observation slot, awaiting data).

### T4 — Read each Spark’s hardware without double-counting memory

Add independent GPU, temperature, memory pressure and network collectors. Render live hardware cards and a Spark detail panel from the shared snapshot. Keep the existing available-memory reader as the only source of that field. Use the same keys with or without the history provider.

- Mapped User Stories — HOST-01
- Blocked by: T2
- Own `src/hardware/package.blood`, `src/hardware/linux.blood`, `src/hardware/nvml.blood`, `src/hardware/network.blood`, `src/hardware/panel.blood`, `src/hardware/native/**`, `src/hardware/assets/**`, `tests/cases/HOST-01.py` and `tests/live/HOST-01.py`.
- Contract — Register `Collector` and `Panel` implementations for GPU activity, GPU watts, GPU and system °C, total unified bytes, stall percentage, Ethernet bytes/s and RDMA link state and per-direction bytes/s. Read named sensors, isolate unavailable capabilities and retain per-port provenance. No CUDA allocation or per-tick shell process.

#### Verification

- HOST-01 Gate 1 — `python scripts/check.py HOST-01`. Compare known counters with displayed values and units. Count shared memory once. After a network counter reset show a gap. With an unavailable GPU library or denied sensor keep every unaffected reading visible. Never add overlapping network paths. Check a first sample, a slow sensor and the GPU-only power label.
- HOST-01 Gate 2 — `python scripts/live.py HOST-01`. Open each machine and compare the readings with independent system readings taken at the same time. Save a side-by-side table, including an unavailable field. Use the actual three GB10 hosts for the hardware claim.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](#verification-contract) and attach the observations to the ticket.

#### Documents to update

- `docs/specification/hardware/README.md` and `docs/specification/hardware/readings.md` for the behavior and public surface above.
- `docs/specification/hardware/stories/readings.md` for HOST-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0004-optional-hardware-probes.md` and `docs/adr/README.md` for the hardware decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for hardware and `src/hardware/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for HOST-01.
- `GLOSSARY.md` (unified memory and memory pressure).

### T5 — Discover locally served vLLM models without host administration

Display automatic local service discovery and model changes even when workers have no serving endpoint. Read one bounded metrics response per local service each second and cache permitted model inventory separately. Keep service failure independent of hardware collection.

- Mapped User Stories — FIND-01
- Blocked by: T2
- Own `src/discovery/package.blood`, `src/discovery/local.blood`, `src/discovery/inventory.blood`, `src/discovery/metrics.blood`, `src/discovery/panel.blood`, `src/discovery/native/**`, `src/discovery/assets/**`, `tests/cases/FIND-01.py` and `tests/live/FIND-01.py`.
- Contract — Publish sanitized `ServiceEvidence`, canonical local service identity, generation, alias list, current peer observations and typed counter/gauge/histogram samples through the T2 interfaces. Register a service list panel. Reuse one metrics acquisition between discovery and inference. Query only the local allowlist. Reject redirects, excessive responses and sensitive name material. Never read arbitrary process arguments or credentials.

#### Verification

- FIND-01 Gate 1 — `python scripts/check.py FIND-01`. Start a serving endpoint, add a second name and replace its model. Show the names under the same service until replacement. When access is denied, a response is malformed, or the service stops, keep hardware visible and suppress unverified names. Test safe labels from metrics alone, restricted bindings, redirects, oversized replies and an inventory refresh without a second metrics read.
- FIND-01 Gate 2 — `python scripts/live.py FIND-01`. Run two successive model inventories on a registered test host, then withdraw the endpoint. Capture discovery, replacement and the service warning while that Spark continues to report hardware. Confirm discovery with an authorized running model.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](#verification-contract) and attach the observations to the ticket.

#### Documents to update

- `docs/specification/discovery/README.md` and `docs/specification/discovery/models.md` for the behavior and public surface above.
- `docs/specification/discovery/stories/models.md` for FIND-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0005-bounded-local-discovery.md` and `docs/adr/README.md` for the discovery decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for discovery and `src/discovery/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for FIND-01.
- `GLOSSARY.md` (serving endpoint, alias, service generation).

### T6 — Review ambiguous workers and preserve valid membership

Infer worker relationships between registered peers, render separate candidate cards and let the administrator confirm or dismiss a specific match. Restore a decision only against fresh matching evidence. Keep unrelated same-name deployments separate. Invalidate outdated choices when the model, head, service generation or participants change.

- Mapped User Stories — GROUP-01
- Blocked by: T3, T5
- Own `src/membership/package.blood`, `src/membership/matcher.blood`, `src/membership/decisions.blood`, `src/membership/review.blood`, `tests/cases/GROUP-01.py` and `tests/live/GROUP-01.py`.
- Contract — Register a membership `Projector`, Review match, `POST /api/v1/matches/{id}/confirm` and `POST /api/v1/matches/{id}/dismiss`. Require administrator authentication and an evidence revision. A stale revision yields 409 with the current candidate. Publish confirmed, inferred and unresolved identities plus coverage via the T2 snapshot contract. Keep past membership attached to its own time range. Expose eligibility before aggregation. Integrated totals belong to T8.

#### Verification

- GROUP-01 Gate 1 — `python scripts/check.py GROUP-01`. Match a head and two workers after three consistent observations, then introduce conflicting evidence. Keep uncertain services out of the eligible set for totals. A name or link alone cannot group workers. Earlier observations keep their original group. Test confirmation, dismissal and a stale confirmation after a model change. Preserve valid choices across a Hub restart after fresh evidence. Two deployments with the same name stay distinct.
- GROUP-01 Gate 2 — `python scripts/live.py GROUP-01`. Inspect one inferred group, introduce an ambiguous test worker and open Review match. Capture separate cards before confirmation, the resulting group, and re-evaluation after switching the model. Compare a confirmed three-machine deployment with its actual participants.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](#verification-contract) and attach the observations to the ticket.

#### Documents to update

- `docs/specification/membership/README.md` and `docs/specification/membership/review.md` for the behavior and public surface above.
- `docs/specification/membership/stories/review.md` for GROUP-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0006-membership-evidence.md` and `docs/adr/README.md` for the membership decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for membership and `src/membership/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for GROUP-01.
- `GLOSSARY.md` (inferred match, confirmed match).

### T7 — Show throughput, queue, cache and meaningful first-token latency

Show each service’s derived measurements and trends. Compute current rates, queue, cache and the one-minute latency estimate from the T5 observations. Preserve engine scope. Count each generation series once and omit conflicting contributions. Show sample count and an explicit insufficient-data state.

- Mapped User Stories — RATE-01
- Blocked by: T3, T5
- Own `src/inference/package.blood`, `src/inference/series.blood`, `src/inference/histogram.blood`, `src/inference/panel.blood`, `tests/cases/RATE-01.py` and `tests/live/RATE-01.py`.
- Contract — Register a service `Projector` and `Panel`. The aggregation input is a set of eligible service identities from the snapshot contract. When no membership provider runs, display per-service values only. Test multi-service aggregation through the public projection with explicit eligible sets. Exercise real membership-driven totals in T8. No second scraper.

#### Verification

- RATE-01 Gate 1 — `python scripts/check.py RATE-01`. Two names on a single 42-token/s source yield 42. A distinct 26-token/s source adds 26 only when included. Compare 19 and 20 first tokens in one minute. Test empty traffic, invalid counters, missing buckets and resets. Show unavailable values instead of spikes. Vary arrival time and engine scope. Check queue counts, cache percentages, an open-ended percentile and recovery after 60 valid seconds following a gap.
- RATE-01 Gate 2 — `python scripts/live.py RATE-01`. Send a known stream through the test service, including a slowdown. Compare the screen with its counters and first-token distribution. Capture 19 versus 20 observations and the reset gap. Cross-check an authorized live service independently.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](#verification-contract) and attach the observations to the ticket.

#### Documents to update

- `docs/specification/inference/README.md` and `docs/specification/inference/performance.md` for the behavior and public surface above.
- `docs/specification/inference/stories/performance.md` for RATE-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0007-service-counter-identity.md` and `docs/adr/README.md` for the inference decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for inference and `src/inference/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for RATE-01.
- `GLOSSARY.md` (time to first token, generation rate, KV cache).

### T8 — Trace one slowdown from desktop or phone

Compose the overview, hardware details, service indicators and membership review using the same Hub time axis. Preserve selected seconds across navigation, label gaps, expiry and offline states, and use accessible warnings. Verify aggregate coverage against the real T6 and T7 providers.

- Mapped User Stories — VIEW-01
- Blocked by: T4, T6, T7
- Own `src/overview/package.blood`, `src/overview/page.blood`, `src/overview/details.blood`, `src/overview/assets/timeline.js`, `src/overview/assets/overview.css`, `tests/cases/VIEW-01.py` and `tests/live/VIEW-01.py`.
- Contract — Extend the existing routes for `/` and `/sparks/{agentId}` inside the protected Hub shell, with selection and return navigation. Consume both registered projections. Cover status changes while viewing history and never join lines across a gap. Re-run GROUP-01 and RATE-01 with all providers enabled. Keep the captured study in the plan as illustration only.

#### Verification

- VIEW-01 Gate 1 — `python scripts/check.py VIEW-01`. At 320, 390, 768 and 1,376 pixels select an event, open details and return. Preserve the selected second. Show a gap at that second, never a nearby value. When it ages out, indicate expiry. Test keyboard and touch, long names and lost connectivity. Check no page overflows. Count a confirmed service once and exclude unresolved contributions.
- VIEW-01 Gate 2 — `python scripts/live.py VIEW-01`. Select a slowdown on the overview, open the second Spark, compare its memory pressure, and return. Save phone and desktop captures showing the same time and a missing reading on the third Spark. Check a disconnected view never appears live.
- Run `python scripts/check.py GROUP-01`, `python scripts/check.py RATE-01`, `python scripts/live.py GROUP-01` and `python scripts/live.py RATE-01` with membership and rates enabled.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](#verification-contract) and attach the observations to the ticket.

#### Documents to update

- `docs/specification/overview/README.md` and `docs/specification/overview/timeline.md` for the behavior and public surface above.
- `docs/specification/overview/stories/timeline.md` for VIEW-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0008-shared-selection.md` and `docs/adr/README.md` for the overview decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for overview and `src/overview/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for VIEW-01.
- `README.md` (reading the overview and navigating a slowdown).

### T9 — Compare the cost of the two deployments

Provide an operator-run comparison of both placements with matched inference trials. Report all process, container and agent costs, missed observations and both inference measures. Exercise three real machines under separately authorized conditions. Keep research captures and measurement reports outside telemetry retention.

- Mapped User Stories — COST-01
- Blocked by: T8
- Own `src/measurement/package.blood`, `src/measurement/report.blood`, `tests/hardware/protocol.md`, `src/measurement/main.blood`, `tests/cases/COST-01.py` and `tests/live/COST-01.py`.
- Contract — Provide `cendele measure compare --input TRIALS --output REPORT`. Consume operator-collected aggregate trial records only. Output a readable local report with workload identity, placement, baseline, paired deltas, target misses, sample size, dispersion and inconclusive reasons. The command cannot deploy, start a model or change machine state. Hardware trials require explicit authorization. A rehearsal cannot support a hardware-performance claim.

#### Verification

- COST-01 Gate 1 — `python scripts/check.py COST-01`. Produce a report from matched readings with known differences. Include a target miss, a missing baseline and a changed workload. Report the miss, mark incomplete comparisons inconclusive and keep missing measurements distinct from zero. Check each agent and the empty Hub against their targets. Reject fewer than three matched pairs as inconclusive.
- COST-01 Gate 2 — `python scripts/live.py COST-01`. Rehearse the comparison locally. Run matched monitoring-off and monitoring-on trials on authorized hardware for each placement, including multiple tabs and an unreachable Hub. Save the paired inference results, resource totals, missed samples and variation. A local rehearsal alone cannot establish hardware cost.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](#verification-contract) and attach the observations to the ticket.

#### Documents to update

- `docs/specification/measurement/README.md` and `docs/specification/measurement/comparison.md` for the behavior and public surface above.
- `docs/specification/measurement/stories/comparison.md` for COST-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0009-paired-overhead-evidence.md` and `docs/adr/README.md` for the measurement decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for measurement and `src/measurement/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for COST-01.
- `README.md` (interpreting the local comparison), `docs/specification/engineering/README.md` (measurement protocol), `docs/DOCUMENTATION_GOVERNANCE.md` (add a trigger for changes to benchmark definitions and denominators). `tests/hardware/protocol.md` (link it from the capability README).
