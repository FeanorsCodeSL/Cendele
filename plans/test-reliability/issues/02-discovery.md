# Verify actual refreshes and endpoint readiness

Status: Doing
Branch: test/reliability-discovery
Blocked by:
Mapped User Stories: US-03 in [spec](../spec.md).

## Scope

tests/cases/FIND-01.py, tests/cases/FIND-02.py and tests/support/engines.py. Use history and request journal for actual model refresh, preserving exact cadence, alias and generation checks. Verify exact address/family for readiness including same port on two addresses and IPv6, keep proxy early refusal behavior. Exercise stable refusal vs process takeover, correct proven retry false positives without brittle wall clock assumptions. Preserve stopped service warnings. Inspect rate_8111 single snapshot and fix if reproduced. Keep existing product behavior.

## Verification

Prove failure first. Keep automated positive and negative controls for changed selection behavior. Verify the US-03 matrix including boundary and failure cases with `python scripts/check.py FIND-01`, `python scripts/check.py FIND-02` and `python scripts/docs/check_knowledge_base.py`, all exit 0. Record counts, failures, skips, cleanup and elapsed time. Coordinator repeats on combined Gate 1 via `python scripts/check.py all`, verifies affected live journeys per the matrix, then runs independent review.

## Resources

Use the isolated worktree and its own Docker image tags, random ports and disposable volumes. Never share a selector in the same checkout. No queue needed for unique tags. Bound waits and clean up only your own disposable outputs after consumers exit. Coordinator owns integrated evidence and worktree removal.

## Documents to update

none. Existing FIND contracts stand. Report fixture and diagnostic changes to coordinator.
