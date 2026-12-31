# Verification playbook

Use these commands at the repository root for deterministic checks and independent live proof.

The live harness scopes Docker image tags by checkout and selected story. Run each selector only once at a time in the same checkout so parallel captures resolve the image used for that journey.

## Prerequisites and environment setup/teardown

Use Git, Python 3.11+ with PyYAML for `INST-01` and `all`, Docker with Linux containers, the Compose plugin and buildx. Enable emulation for the other Linux architecture. The initial build downloads Ubuntu 24.04 packages, a checksum-verified Blood `0.0.24` archive, and during `agent` builds Ubuntu's `curl` source package (`apt-get source curl`) plus the checksum-verified NVIDIA `open-gpu-kernel-modules` `580.196.07` archive and `580.142` `cl00de.h`. The Chromium image pinned in `tests/support/chromium.py` runs the live browser journeys, the deterministic `scripts/check.py` browser suites (`HOST-01`, `HOST-02`, `HOST-03`, `LIVE-02`, `RATE-02`, `VIEW-01` and `VIEW-02`), and the Python fixture containers for `HUB-02`, `PAIR-01`, `FIND-01`, `FIND-02`, `GROUP-01`, `GROUP-02` and `RATE-01`. Test containers use random loopback ports and disposable volumes. The runners remove their containers and volumes, retaining Docker build cache and local evidence under `.artifacts/<ID>/`. Use a checkout on local storage.

## Fast per-ticket / per-bug live checks

- `python scripts/live.py HUB-01` opens the production Hub in Chromium with an isolated trust store, signs in, restarts the server and signs out. Inspect the dashboard and signed-out images and the redacted evidence.
- `python scripts/live.py HUB-02` exercises serving certificate renewal and a replacement issuer. Check the fingerprints and Chromium warning capture. Do not bypass an interstitial.
- `python scripts/live.py all` runs every contracted live suite: the Chromium browser journeys, the offline `COST-01` CLI rehearsal, and the `INST-01` release packaging and upgrade journey. Repeat the deployment checks on authorized physical hosts before claiming compatibility on those machines.
- `python scripts/live.py PAIR-01` uses three native Linux agent processes in disposable containers. Verify the roster, fresh reports after restart and certificate renewal, and rejected reuse. Inspect `.artifacts/PAIR-01/`. Physical co-location and installation remain separate operator checks.
- `python scripts/live.py HOST-01` compares agent readings with local Linux counters and records substitutions in `.artifacts/HOST-01/`. Verify NVIDIA fields, permissions and RDMA separately on each authorized GB10 before claiming physical coverage.
- `python scripts/live.py HOST-02` sends authenticated synthetic reports for a driver update, both trial outcomes, an unsupported driver and an older agent, and checks the driver line live and at a selected second on overview and details. Inspect `.artifacts/HOST-02/`. Production images disable the hardware fixture, so driver selection is proved by `python scripts/check.py HOST-02`.
- `python scripts/live.py HOST-03` compares the memory shown for one native agent with that process's own `VmRSS`, live and at a selected second, beside a synthetic older agent that must read `Unavailable`. Inspect `.artifacts/HOST-03/`. The figure on a physical Spark is a separate operator check, because its driver page and system libraries differ.
- `python scripts/live.py LIVE-01` opens two views on the same live agent. Allow a full fifteen-minute window for eviction and inspect the restart evidence in `.artifacts/LIVE-01/`.
- `python scripts/live.py LIVE-02` exercises sensor loss, agent silence, recovery and browser disconnection against local disposable services. Inspect `.artifacts/LIVE-02/`.
- `python scripts/live.py FIND-01` changes and withdraws a controlled local service. Inspect `.artifacts/FIND-01/`. Confirm actual process and socket visibility and model identity on an authorized installation of each engine separately.
- `python scripts/live.py FIND-02` shows six simulated engines on Spark detail and stops one. Inspect `.artifacts/FIND-02/`. Confirm real engines, containers and published ports on an authorized Spark separately.
- `python scripts/live.py RATE-01` checks a known stream and slowdown against browser readings in `.artifacts/RATE-01/`. Cross-check with an independently observed workload of each engine on authorized hardware.
- `python scripts/live.py RATE-02` sends synthetic reports for a live-counting, a slot-read and an averaged engine for over a minute, then a long prompt. Inspect `.artifacts/RATE-02/`. Compare with real engines on an authorized Spark separately.
- `python scripts/live.py GROUP-01` exercises automatic grouping, an uncertain association, confirmation and a model change in a browser. Inspect `.artifacts/GROUP-01/`. Compare the group with actual participants on an authorized deployment separately.
- `python scripts/live.py GROUP-02` sends authenticated synthetic reports for a vLLM group and an SGLang group on shared Sparks while a second vLLM starts and stops, then opens a past second. Inspect `.artifacts/GROUP-02/`. Compare with physical groups on authorized Sparks separately.
- `python scripts/live.py VIEW-01` follows a slowdown from overview to Spark details and back. Inspect phone and desktop captures, a missing reading and a disconnected view under `.artifacts/VIEW-01/`.
- `python scripts/live.py VIEW-02` sends synthetic reports for a vLLM group, an averaged engine and a slot-read engine with a gap, opens the missing second, then switches to thirty services. Inspect the 390 and 1,376 pixel captures under `.artifacts/VIEW-02/`. Compare with real engines on authorized Sparks separately.
- `python scripts/live.py COST-01` runs the offline comparison on controlled trials. Inspect `.artifacts/COST-01/` and keep rehearsal evidence separate from [authorized physical trials](../../tests/hardware/protocol.md).
- `python scripts/live.py INST-01` builds production (`TESTING=0`) Hub, ARM64 agent `binary`, and `measure` `binary` exports, packages `v0.1.0` and `v0.2.0` releases with `scripts/package.py`, deploys the Hub via the release Compose and setup script, installs the ARM64 `.deb` inside `ubuntu:24.04` (`linux/arm64`) via `install-agent.sh` (`SHA256SUMS`-verified), pairs and streams live readings, upgrades both Hub and `.deb` agent in place without re-pairing, verifies uninstall keep and purge, and writes `.artifacts/INST-01/evidence.json`. Physical systemd boot enablement and DGX Spark hardware checks remain separate operator checks.

## Human-gated full sweeps

Changes to live machines and full physical cluster sweeps require direct user authorization. A local architecture check verifies an image and a process, without establishing hardware compatibility.

## Manual release and physical-host checks

- Build the [native agent](../../README.md#build-from-source) (`--target binary --build-arg ROLE=agent`) and inspect the exported `curl-version`, `curl-COPYING`, `nvidia-COPYING` (`scripts/build.py` copies `/driver/COPYING` beside the curl notices) and `ldd .build/linux-arm64/cendele` on matching Linux. The release links system OpenSSL (`libssl3t64` on Ubuntu 24.04) and has no shared `libcurl` dependency.
- On an authorized DGX Spark with a [listed driver](../specification/hardware/gpu.md#layouts-and-build-time-headers), check that the running `cendele-agent` service maps `/dev/nvidiactl` read-only without loading NVML or CUDA, compare fresh readings with independent NVIDIA samples, and remeasure process cost after driver updates.

## Gate 1 deterministic checks reference

- `python scripts/check.py HUB-01` verifies console setup, private state, authentication and sign-out on amd64 and arm64.
- `python scripts/check.py HUB-02` exercises the certificate clock, renewal failures and identity checks.
- `python scripts/check.py all` selects all contracted cases. Each run checks documentation, validates Compose, stages sources, runs Blood check and native tests, builds the executable and runs the selected cases. Docker may reuse an identical build layer.
- `python scripts/docs/check_knowledge_base.py` runs the documentation check alone.
- `python scripts/check.py PAIR-01` builds the Hub and native agent for the Docker host. It checks pairing, identity, replay and report admission.
- `python scripts/check.py HOST-01` checks counters, units, gaps, resets, independent sensor failures and changing or frozen shared GPU readings.
- `python scripts/check.py HOST-02` checks each listed driver on its page layout, the trial of unlisted 580 drivers, the management library fallback without a missed report, and the driver line at 320 and 1,376 CSS pixels. Rejected trials last ten seconds each. It also compiles `tests/native/hardware/trial.c` with the production page reader and a controlled clock, which checks the last nanosecond before the trial limit and the limit itself.
- `python scripts/check.py HOST-03` checks the agent's own memory against its `VmRSS` within 1 MiB, then its live, missing, stale and selected values and an older agent at 320, 390 and 1,376 CSS pixels.
- `python scripts/check.py LIVE-01` checks retention, jitter, replay, cursor reset and fan-out. `python scripts/check.py LIVE-02` checks contact and sensor boundaries.
- `python scripts/check.py FIND-01` first compiles `tests/native/discovery/listeners.c` with the production listener selection code in the Docker toolchain and runs it without network access. The socket and HTTP scenarios then cover local bindings, model aliases, inventory changes, input limits, service failures, repeated process scans and worker withdrawal while connected. It distinguishes high counts on unrelated ports from overflow on a configured port. During overflow, the same connected peer must disappear and return after recovery while services stay distinct.
- `python scripts/check.py FIND-02` runs five Sparks in parallel against simulated engines that log every connection and request: six engines at ports of their own, limited engines, allowed addresses identified by their answer, Ollama and router runners, and containers behind published ports and on a bridge. `Unexpected` and `forbidden` failures print the logged requests.
- `python scripts/check.py RATE-01` checks engine scopes, disjoint totals, counter resets and first-token windows.
- `python scripts/check.py RATE-02` checks one-minute averages, requests in progress, never-reported against missing readings, totals with an averaged service, stale and selected seconds in a browser.
- `python scripts/check.py GROUP-01` checks corroboration, eligibility, stale decisions, persistence and history. `PersistedMatchStartup` checks startup at the 1 MiB boundary, refusal without rewriting oversized or inconsistent choices, and recovery after restoring a valid row.
- `python scripts/check.py GROUP-02` checks groups on shared Sparks, mismatched engines and ports, engines that start and stop, older agents, recorded totals, and choices saved with whole-Spark evidence.
- `python scripts/check.py VIEW-01` verifies the synchronized selection at 320, 390, 768 and 1,376 CSS pixels, gaps, expiry, accessible controls and combined group eligibility.
- `python scripts/check.py VIEW-02` checks the added figures and their note, a row and a line per model, several engine scopes, excluded and stopped services, older agents, and thirty services at 320, 390, 768 and 1,376 CSS pixels.
- `python scripts/check.py COST-01` tests paired differences, target boundaries, incomplete evidence and unmatched workloads.
- `python scripts/check.py INST-01` checks release Compose, reproducible packages, both `cendele-measure` architectures, agent checksum verification, ARM64 Debian package migration and removal, and the tarball fallback. The POSIX installer runs against a Docker shim. See [installer coverage](#installer-coverage) for platform and workflow checks.

## Installer coverage

| Check | What it exercises |
|---|---|
| `python scripts/check.py INST-01` on Windows with Linux containers | PowerShell install, upgrade, ownership checks and removal against Docker. On other hosts this case only checks for expected text in `install.ps1`. |
| `ReleasePackagingAndDebLifecycle` in `tests/cases/INST-01.py` | Tests missing and duplicate policy includes, both checkout commands, isolated release scripts and direct `dpkg -P`. The ARM64 purge fixture runs with `--network none` and container-local `SYS_PTRACE` so Ubuntu's `userdel` can inspect `/proc/<pid>/root` for a process running as the agent. Checks shared primary and supplementary groups, refused ownership, failure status, retained account record and retry. |
| `windows-scripts` in `.github/workflows/ci.yml` | Windows PowerShell parsing, parameter checks, checksum rejection, unmanaged purge refusal and install output with a Docker shim. |
| `python scripts/live.py INST-01` | Production images and the host's installer against Docker. Run on Windows for PowerShell and on a POSIX host for `install.sh`. |
| `WorkflowContracts` in `tests/cases/INST-01.py` | Requires PyYAML. Checks permissions, mandatory verification before publication, public-only attestations and promotion order. An offline image index exercises per-platform Hub digest selection, missing or malformed entries and exclusion of attestations. |
