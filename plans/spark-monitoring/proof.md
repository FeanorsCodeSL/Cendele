# Cendelë · local verification

The three-Spark implementation is integrated on `feat/spark-monitoring`. The [specification](spec.md), [contract](delivery.md) and [operating guide](../../README.md) describe the behavior. This record covers product revision `427a9a39f720ef2ce34aaaedafd20f796ad656b1`. The evaluation kit, transcripts and redacted captures are local artifacts, outside Git.

## Glass-Box Proof Bundle

### Story-to-Test

| Story | Public cases in `tests/cases/<ID>.py` | Result |
|---|---|---|
| HUB-01 | `DashboardAccess` | 3 passed |
| HUB-02 | `HubTrust` | 6 passed |
| PAIR-01 | `Registration`, `NativeService` | 9 passed |
| LIVE-01 | `RollingWindow` | 4 passed |
| LIVE-02 | `MissingReadings` | 1 passed |
| HOST-01 | `Hardware` | 4 passed |
| FIND-01 | `main` | 1 journey passed |
| GROUP-01 | `Membership` | 8 passed |
| RATE-01 | `Performance` | 5 passed |
| VIEW-01 | `SharedTimeline` | 4 passed |
| COST-01 | `Comparison` | 11 passed |

The matching live entry points are `tests/live/<ID>.py`. The [story index](../../docs/specification/stories.md) links to the product contracts. No test cases were skipped in the local deterministic run.

### Gate 1 (Deterministic Quality Gate)

- `python scripts/check.py all` exited 0 on the integration branch. Eleven suites passed, comprising 55 unittest cases and one discovery journey. See `.build/final-all.log` for names and results.
- The [harness](../../scripts/harness.py) runs Compose validation, builds Linux amd64 and arm64 Hub images and builds the native commands. The [build](../../scripts/build.py) stages each role with Blood 0.0.24 offline. `blood check`, `blood test --release --engine native` and `blood build <entry> --release --opt s -o /out/cendele` passed. Native tests comprise 26 Hub, 14 agent and 4 comparison cases. BuildKit reused identical layers where available. Linked adapter compilation uses `-Wall -Wextra -Werror`.
- `python scripts/docs/check_knowledge_base.py` found zero issues across 72 Markdown files on the tested product revision and 73 including this record. `git diff --check` passed. No server-side analysis command is configured.
- The initial independent VIEW-01 run exposed a one-second label mismatch on navigation. `RollingWindow.test_selected_slot_has_one_time_label_across_ticks_cursors_and_viewers` reproduced the failure. The Hub now maps each monotonic slot to one wall second per boot. Separate live image tags prevent simultaneous story checks from recording another build’s tag. See `.build/slot-regression.log`, `.build/before-slot-fix/verify-VIEW-01.log` and `.build/slot-fixed.log`.

### Gate 2 (Independent Live E2E Proof)

Fresh verifiers ran the following commands against Docker Desktop Linux amd64 with disposable trust, Chromium and isolated local processes. The corrected build passed the local journeys. Physical acceptance remains blocked. For each row, the log is `.build/verify-final-<ID>.log` and the proof is `.artifacts/<ID>/evidence.json` with the adjacent captures.

| Command | Observation |
|---|---|
| `python scripts/live.py HUB-01` | Trusted sign-in, empty roster, retained session after restart and sign-out protection. |
| `python scripts/live.py HUB-02` | Renewal changed the serving leaf and retained the issuer. Chromium blocked the replacement issuer. |
| `python scripts/live.py PAIR-01` | Three paired Linux processes on one Docker VM, renewed certificate, restart, replay rejection and refusal of a changed issuer. |
| `python scripts/live.py LIVE-01` | Two Chromium tabs matched 60 consecutive reports including slots, receipt times and sequences 6–65. After 900.191 s the oldest slot moved from 7662 to 7667 and 900 readings remained. Restart kept North Spark registered and returned an empty history. |
| `python scripts/live.py LIVE-02` | A sensor went stale at 3,145 ms and the Spark went offline at 10,257 ms. The peer kept reporting. Recovery left a ten-second gap. Blocking browser traffic produced a separate dashboard warning. |
| `python scripts/live.py HOST-01` | 39 comparisons in `comparison.csv`, including Linux counters, missing sensors and substituted NVML, thermal and RDMA sources. |
| `python scripts/live.py FIND-01` | Local controlled HTTP endpoint advertised Atlas and its alias, switched to Birch and then disappeared. Hardware readings continued. |
| `python scripts/live.py GROUP-01` | Local TCP workers and a controlled service produced an inferred match, then an ineligible ambiguous set. Confirming the workers restored eligibility. Changing models invalidated it. |
| `python scripts/live.py RATE-01` | Controlled counter stream moved from 42 to 10 tokens/s. At 19 observations first-token p95 was unavailable. At 20 it was 150 ms. Reset left a gap. |
| `python scripts/live.py VIEW-01` | Controlled HTTPS observations at 05:25:09 showed 9 tokens/s, 350 ms first-token p95, 6 queued, 87.5% cache, 18.75% stalls on Spark 2 and a gap on Spark 3. Both Chromium viewport sizes retained the selection across navigation and recovered after disconnection. |
| `python scripts/live.py COST-01` | The release command processed 74 synthetic records, two separate empty Hubs and 36 matched pairs across 12 groups without networking. |

#### Local resource readings

`.artifacts/measurement/` holds local measurement scripts and outputs. The two short runs used separate Linux amd64 agent processes in Docker with controlled HTTP metrics, one encrypted Hub connection per agent, an internal Docker bridge, no NVIDIA driver and no real inference. These are diagnostic samples on one workstation. They cannot establish placement or inference impact.

| Measurement | No tabs · 90 s | Two tabs · 75 s |
|---|---:|---:|
| Agent RSS, range across three processes | 8.67–8.82 MiB | 8.55–8.73 MiB |
| Agent CPU, one core | 0.200–0.211% | 0.186–0.226% |
| Receive plus transmit per agent | 1.45–1.47 KiB/s | 1.45 KiB/s |
| Missed agent ticks | 0 | 0 |
| Paired Hub RSS at end | 12.13 MiB | 12.15 MiB |
| Hub CPU, one core | 0.322% | 0.466% |
| Process writes during sampling | 0 bytes | 0 bytes |

- `local-bridge-release.json` and `local-tabs-release.json` include raw counter pairs. RSS includes mapped pages. Network bytes cover both directions reported by the virtual interface, excluding local loopback. A separate Chromium container including the driver measured 373.83 MiB and 6.45% of a core with one background tab. This includes browser overhead and container memory.
- `local-outage.json` records a 14.13 s interruption of the test Hub’s internal Docker bridge. Three running agents returned online within 1.66 s of reconnect. All three retained identity and a 15-slot gap. Each next observed source tick was 16 ahead of the previous one.
- `login-release.json` records five sign-ins on the empty Hub. Resident memory settled to 11,260 KiB (11.00 MiB). Peak was 43,520 KiB (42.50 MiB), missing the strict 30 MiB target. The Hub releases the large authentication allocation after use. Password settings are unchanged.
- `local-full-release.json` used 901 accelerated seconds and three controlled reporters. The Hub retained 2,700 observations at 16,428 KiB and recorded no additional write bytes. The cold snapshot contained 2,408,231 compact JSON bytes. A cursor with no changes returned 5,619 bytes.
- `compose-amd64.json`, `compose-arm64.json` and `local-arm64.json` record local trusted sign-in, session persistence on restart and an emulated ARM64 agent pairing with an x86-64 Hub. `kit.json` records a 974,320-byte ARM64 agent and equivalent CLI results on both architectures. `.build/release/cendele-local.tar.gz` includes the prebuilt images, binaries and sources. Matching checksums are beside it.

### Gate 3 (Cross-Model Adversarial Review)

Rounds run 0/5. Proven findings fixed 0. Review regression tests and dropped claims none. Verdict **blocked** before Round 1. The physical checks in Gate 2 remain open. No early review was requested. The prepared read-only packet is `.build/gate3-review-prompt.md` for Antigravity `gemini-4-neon-xhigh`, effort `xhigh`. No implementation revision has been reviewed. The earlier spec review covered the design.

## Remaining acceptance

- Separate operator authorization, named hosts, workload and time window are needed for physical installation and matched trials. Exercise both Hub placements, the native agents, actual GPU and RDMA permissions, live service discovery, assigned workers, independent counters and reconnection. Run the [measurement protocol](../../tests/hardware/protocol.md). No remote changes or cluster acceptance sweeps have run.
- Keep the plan and all nine integrated tickets open for those results and the implementation review. No Git remote is configured, so the tracker stays local. No pull request, push or Project update was made.
