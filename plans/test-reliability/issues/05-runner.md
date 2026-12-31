# Collect independent failures and document the release check

Status: Doing
Branch: test/reliability-runner
Blocked by:
Mapped User Stories: US-01 in [spec](../spec.md).

## Scope

scripts/harness.py, tests/cases/INST-01.py, engineering governance documents. Retain check=True for prerequisites. Exercise normal, multiple suite failures, abort, single and live results. Audit remaining case and live files and reconcile all shared documentation. The Windows setup follow-up on test/reliability-windows owns the CI Docker shim under .github/workflows/ci.yml. Reproduce a non-ASCII path in the fixture, run its exact windows-scripts block under Windows PowerShell with default and non-ASCII temp roots, recheck workflow contracts and docs. Also fix the confirmed delayed reader in tests/live/LIVE-02.py. Preserve the 3–5 s and 10–12 s warning windows through rendered browser events. Verify delayed and normal live journeys, plus the LIVE-02 deterministic suite. Specifically own the additional HUB-01, HOST-03, LIVE-02, RATE-01/02, GROUP-02, COST-01 reviews. Verify shared support impact and repeat affected local live journeys.

## Verification

Prove failure first. Keep automated positive and negative controls for changed selection behavior. Verify the US-01 matrix including boundary and failure cases with `python scripts/check.py INST-01` and `python scripts/docs/check_knowledge_base.py`, all exit 0. Record counts, failures, skips, cleanup and elapsed time. Coordinator repeats on combined Gate 1 via `python scripts/check.py all`, verifies affected live journeys per the matrix, then runs independent review.

## Resources

Use the isolated worktree and its own Docker image tags, random ports and disposable volumes. Never share a selector in the same checkout. No queue needed for unique tags. Bound waits and clean up only your own disposable outputs after consumers exit. Coordinator owns integrated evidence and worktree removal.

## Documents to update

docs/specification/engineering/README.md, docs/agents/verify.md, docs/adr/1103-test-reliability.md, docs/adr/README.md, docs/specification/engineering/stories/install.md, docs/specification/stories.md, docs/specification/hardware/README.md.
