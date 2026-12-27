# T8 — Trace one slowdown from desktop or phone

Status: Integrated

Branch: t8-overview

Worktree: .worktrees/t8-overview

Session: spark-monitoring

Compose the overview, hardware details, service indicators and membership review using the same Hub time axis. Preserve selected seconds across navigation, label gaps, expiry and offline states, and use accessible warnings. Verify aggregate coverage against the real T6 and T7 providers.

- Mapped User Stories — VIEW-01
- Blocked by: T4, T6, T7
- Own `src/overview/package.blood`, `src/overview/page.blood`, `src/overview/details.blood`, `src/overview/assets/timeline.js`, `src/overview/assets/overview.css`, `tests/cases/VIEW-01.py` and `tests/live/VIEW-01.py`.
- Contract — Extend the existing routes for `/` and `/sparks/{agentId}` inside the protected Hub shell, with selection and return navigation. Consume both registered projections. Cover status changes while viewing history and never join lines across a gap. Re-run GROUP-01 and RATE-01 with all providers enabled. Keep the captured study in the plan as illustration only.

## Verification

- VIEW-01 Gate 1 — `python scripts/check.py VIEW-01`. At 320, 390, 768 and 1,376 pixels select an event, open details and return. Preserve the selected second. Show a gap at that second, never a nearby value. When it ages out, indicate expiry. Test keyboard and touch, long names and lost connectivity. Check no page overflows. Count a confirmed service once and exclude unresolved contributions.
- VIEW-01 Gate 2 — `python scripts/live.py VIEW-01`. Select a slowdown on the overview, open the second Spark, compare its memory pressure, and return. Save phone and desktop captures showing the same time and a missing reading on the third Spark. Check a disconnected view never appears live.
- Run `python scripts/check.py GROUP-01`, `python scripts/check.py RATE-01`, `python scripts/live.py GROUP-01` and `python scripts/live.py RATE-01` with membership and rates enabled.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](../delivery.md#verification-contract) and attach the observations to the ticket.

## Documents to update

- `docs/specification/overview/README.md` and `docs/specification/overview/timeline.md` for the behavior and public surface above.
- `docs/specification/overview/stories/timeline.md` for VIEW-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0008-shared-selection.md` and `docs/adr/README.md` for the overview decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for overview and `src/overview/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for VIEW-01.
- `README.md` (reading the overview and navigating a slowdown).

## Integration evidence

`python scripts/check.py` passed VIEW-01, GROUP-01, RATE-01, HOST-01 and LIVE-02. `python scripts/live.py` passed VIEW-01, PAIR-01, GROUP-01, RATE-01 and HOST-01 using local Docker and Chromium. Controlled reporters showed 9 tokens/s, 350 ms first-token p95, 6 queued, 87.5% cache, 18.75% memory stalls on Spark 2 and a gap on Spark 3 at 05:05:45 on both viewports. Browser loss and reconnection were visible. See `.artifacts/VIEW-01/`. Post-merge VIEW-01 passed four cases at 1c5a9c7. The documentation checker reported zero findings across 67 files. Physical compatibility remains unverified.

[Integration proof and pending physical checks](../proof.md)
