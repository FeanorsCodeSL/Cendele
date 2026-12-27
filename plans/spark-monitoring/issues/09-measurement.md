# T9 — Compare the cost of the two deployments

Status: Integrated

Branch: t9-measurement

Worktree: .worktrees/t9-measurement

Session: spark-monitoring

Provide an operator-run comparison of both placements with matched inference trials. Report all process, container and agent costs, missed observations and both inference measures. Exercise three real machines under separately authorized conditions. Keep research captures and measurement reports outside telemetry retention.

- Mapped User Stories — COST-01
- Blocked by: T8
- Own `src/measurement/package.blood`, `src/measurement/report.blood`, `tests/hardware/protocol.md`, `src/measurement/main.blood`, `tests/cases/COST-01.py` and `tests/live/COST-01.py`.
- Contract — Provide `cendele measure compare --input TRIALS --output REPORT`. Consume operator-collected aggregate trial records only. Output a readable local report with workload identity, placement, baseline, paired deltas, target misses, sample size, dispersion and inconclusive reasons. The command cannot deploy, start a model or change machine state. Hardware trials require explicit authorization. A rehearsal cannot support a hardware-performance claim.

## Verification

- COST-01 Gate 1 — `python scripts/check.py COST-01`. Produce a report from matched readings with known differences. Include a target miss, a missing baseline and a changed workload. Report the miss, mark incomplete comparisons inconclusive and keep missing measurements distinct from zero. Check each agent and the empty Hub against their targets. Reject fewer than three matched pairs as inconclusive.
- COST-01 Gate 2 — `python scripts/live.py COST-01`. Rehearse the comparison locally. Run matched monitoring-off and monitoring-on trials on authorized hardware for each placement, including multiple tabs and an unreachable Hub. Save the paired inference results, resource totals, missed samples and variation. A local rehearsal alone cannot establish hardware cost.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](../delivery.md#verification-contract) and attach the observations to the ticket.

## Documents to update

- `docs/specification/measurement/README.md` and `docs/specification/measurement/comparison.md` for the behavior and public surface above.
- `docs/specification/measurement/stories/comparison.md` for COST-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0009-paired-overhead-evidence.md` and `docs/adr/README.md` for the measurement decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for measurement and `src/measurement/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for COST-01.
- `README.md` (interpreting the local comparison), `docs/specification/engineering/README.md` (measurement protocol), `docs/DOCUMENTATION_GOVERNANCE.md` (add a trigger for changes to benchmark definitions and denominators). `tests/hardware/protocol.md` (link it from the capability README).

## Integration evidence

`python scripts/check.py COST-01` passed 11 cases including regressions for contradictory execution order and missing TrueNAS host totals. `python scripts/live.py COST-01` exercised 74 synthetic records in 12 groups via the release CLI with networking disabled. `python scripts/check.py HUB-01` and `python scripts/check.py HUB-02` passed after adjusting the Ubuntu Hub allocator. A five-login probe saw 11,236 KiB retained and 43,404 KiB peak, above the 30 MiB peak target. The two-tab run recorded 12,404 KiB on the Hub with three local agents. See `.artifacts/measurement/login-runtime.json` and `local-tabs-adjusted.json`. The knowledge checker found zero issues in 72 files. The post-merge check at 079ddcc passed 11 cases. The physical comparison awaits authorization.

[Integration proof and pending physical checks](../proof.md)
