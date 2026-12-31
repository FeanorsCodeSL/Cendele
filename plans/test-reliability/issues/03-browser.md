# Wait for the intended reports and measure retention in Hub slots

Status: Doing
Branch: test/reliability-browser
Blocked by:
Mapped User Stories: US-04 in [spec](../spec.md).

## Scope

tests/cases/VIEW-01.py, tests/cases/VIEW-02.py, tests/live/LIVE-01.py, tests/cases/LIVE-01.py and if necessary tests/support/overview.py. Ensure browser has expected report identities for the selected slot independent of asserted metrics, preserve intentional omissions. Anchor before/after eviction to the initial Hub slot including time already spent on sign-in. Preserve genuine 15-minute proof and tab, restart and screenshot checks. Coordinate fresh LIVE-01 proof with coordinator. Include permanent controls of readiness and delayed setup. No overlapping changes to live fixtures without need.

## Verification

Prove failure first. Keep automated positive and negative controls for changed selection behavior. Verify the US-04 matrix including boundary and failure cases with `python scripts/check.py VIEW-01`, `python scripts/check.py VIEW-02`, `python scripts/check.py LIVE-01` and `python scripts/docs/check_knowledge_base.py`, all exit 0. Record counts, failures, skips, cleanup and elapsed time. Coordinator repeats on combined Gate 1 via `python scripts/check.py all`, verifies affected live journeys per the matrix, then runs independent review.

## Resources

Use the isolated worktree and its own Docker image tags, random ports and disposable volumes. Never share a selector in the same checkout. No queue needed for unique tags. Bound waits and clean up only your own disposable outputs after consumers exit. Coordinator owns integrated evidence and worktree removal.

## Documents to update

none. Coordinator owns shared playbook update. Report changed proof details.
