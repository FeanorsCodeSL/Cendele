# T6 — Review ambiguous workers and preserve valid membership

Status: Integrated

Branch: t6-membership

Worktree: .worktrees/t6-membership

Session: spark-monitoring

Infer worker relationships between registered peers, render separate candidate cards and let the administrator confirm or dismiss a specific match. Restore a decision only against fresh matching evidence. Keep unrelated same-name deployments separate. Invalidate outdated choices when the model, head, service generation or participants change.

- Mapped User Stories — GROUP-01
- Blocked by: T3, T5
- Own `src/membership/package.blood`, `src/membership/matcher.blood`, `src/membership/decisions.blood`, `src/membership/review.blood`, `tests/cases/GROUP-01.py` and `tests/live/GROUP-01.py`.
- Contract — Register a membership `Projector`, Review match, `POST /api/v1/matches/{id}/confirm` and `POST /api/v1/matches/{id}/dismiss`. Require administrator authentication and an evidence revision. A stale revision yields 409 with the current candidate. Publish confirmed, inferred and unresolved identities plus coverage via the T2 snapshot contract. Keep past membership attached to its own time range. Expose eligibility before aggregation. Integrated totals belong to T8.

## Verification

- GROUP-01 Gate 1 — `python scripts/check.py GROUP-01`. Match a head and two workers after three consistent observations, then introduce conflicting evidence. Keep uncertain services out of the eligible set for totals. A name or link alone cannot group workers. Earlier observations keep their original group. Test confirmation, dismissal and a stale confirmation after a model change. Preserve valid choices across a Hub restart after fresh evidence. Two deployments with the same name stay distinct.
- GROUP-01 Gate 2 — `python scripts/live.py GROUP-01`. Inspect one inferred group, introduce an ambiguous test worker and open Review match. Capture separate cards before confirmation, the resulting group, and re-evaluation after switching the model. Compare a confirmed three-machine deployment with its actual participants.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](../delivery.md#verification-contract) and attach the observations to the ticket.

## Documents to update

- `docs/specification/membership/README.md` and `docs/specification/membership/review.md` for the behavior and public surface above.
- `docs/specification/membership/stories/review.md` for GROUP-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0006-membership-evidence.md` and `docs/adr/README.md` for the membership decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for membership and `src/membership/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for GROUP-01.
- `GLOSSARY.md` (inferred match, confirmed match).

## Integration evidence

After syncing inference, python scripts/check.py passed GROUP-01, RATE-01, PAIR-01, LIVE-01 and LIVE-02. The documentation check and the eight integrated GROUP-01 cases on 5bf8686 passed. python scripts/live.py GROUP-01 recorded three native agents on an isolated Docker network. .artifacts/GROUP-01/ shows inference, excluded ambiguous evidence, confirmation and invalidation on a model change. A cursor test verifies corrections to all three cards at the same second. Deployment comparisons on real hardware remain open.

[Integration proof and pending physical checks](../proof.md)
