# T2 — Pair one real host and see its first reading

Status: Integrated

Branch: t2-registration

Worktree: .worktrees/t2-registration

Session: spark-monitoring

Implement Add Spark, the native service and its outbound registration. Show one current available-memory observation per paired host. Keep a single latest snapshot at this stage. Bind authenticated generations and sequence numbers to stable machine identities. Persist names and credentials across restarts. Handle lost replies and credential replacement.

- Mapped User Stories — PAIR-01
- Blocked by: T1
- Own `src/registration/package.blood`, `src/registration/main.blood`, `src/registration/pairing.blood`, `src/registration/ingest.blood`, `src/registration/roster.blood`, `src/registration/sampler.blood`, `deploy/agent/cendele-agent.service`, `deploy/agent/install.sh`, `src/registration/native/**`, `src/registration/assets/**`, `deploy/agent/**`, `tests/support/agents.py`, `tests/cases/PAIR-01.py` and `tests/live/PAIR-01.py`.
- Contract — Provide `cendele agent pair`, `cendele agent run`, Add Spark, `POST /api/v1/pair`, `/api/v1/session`, `/api/v1/reports` and the initial `GET /api/v1/snapshot`. Publish the shared `Observation`, `Measurement`, `ServiceEvidence`, `SeriesKey`, `Snapshot`, `Collector`, `History`, `Projector` and `Panel` contracts, an authenticated observation stream and a generic series renderer. Freeze field and unit registries, optional feature registration and bounded payload fixtures before parallel work. No live host installation from a test runner. Provide the detail shell at `/sparks/{agentId}`. Read both memory fields together. Use native libcurl for authenticated uploads and define the local configuration schema and service permissions.

## Verification

- PAIR-01 Gate 1 — `python scripts/check.py PAIR-01`. Pair three agents. Restart one and renew the Hub certificate. The same three entries return. Race two uses of one code, accept only one, reject a code at expiry and reject a wrong fingerprint before any code leaves the agent. Reject forged reports. Recover a lost reply using a replacement code and revoke the previous credential. Reject malformed, duplicate, superseded, oversized and incompatible reports without refreshing the machine. Exercise a co-located host and an escaped display name.
- PAIR-01 Gate 2 — `python scripts/live.py PAIR-01`. In Add Spark, issue separate codes, pair three agents, restart one and renew the Hub certificate. Show the same three names with fresh readings. Demonstrate rejection on replay and on a changed Hub identity using test agents. Save a redacted roster.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](../delivery.md#verification-contract) and attach the observations to the ticket.

## Documents to update

- `docs/specification/registration/README.md` and `docs/specification/registration/pairing.md` for the behavior and public surface above.
- `docs/specification/registration/stories/pairing.md` for PAIR-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0002-agent-identity.md` and `docs/adr/README.md` for the registration decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for registration and `src/registration/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for PAIR-01.
- `README.md` (agent installation, pairing and recovery), `GLOSSARY.md` (pairing code, agent identity).

## Integration evidence

Revision c006a44 integrated at f7b0190. Gate 1 ran `python scripts/check.py all` with 18 public checks, seven Hub and four agent Blood tests, plus a clean documentation check. The integrated checkout repeats `python scripts/check.py PAIR-01`. `python scripts/live.py PAIR-01` on local Linux amd64 used a trusted Chromium profile and three agent processes sharing the VM network and kernel. See `.artifacts/PAIR-01/evidence.json` and `roster.png`. A separate emulated ARM64 release binary (363,568 bytes) paired with an amd64 Hub and posted sequences 1 and 2. A 60-second spot check before adding other collectors measured 60 reports each, 12,620–12,648 KiB RSS and 0.017–0.050% of one core per agent, 10,784 KiB Hub steady and 43,244 KiB high-water including password verification. See `.artifacts/PAIR-01/local-sampling.json`. A disposable experiment replacing only the distro libcurl link with Ubuntu's patched HTTP-only static library reduced a local agent reading from 12,668 to 8,180 KiB RSS at the expense of executable size. This variant needs verification with all collectors and rebuilt releases for library updates. No native GB10 measurement or live deployment. Independent proof remains pending.

[Integration proof and pending physical checks](../proof.md)
