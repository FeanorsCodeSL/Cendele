# Witness database contention inside the real lock window

Status: Doing
Branch: test/reliability-locks
Blocked by:
Mapped User Stories: US-05 in [spec](../spec.md).

## Scope

tests/support/hub.py, tests/cases/HUB-02.py, PAIR-01.py and GROUP-01.py under tests/cases. If required isolate wait signal in src/access/native/state.c and isolate scheduled ticks in src/access/native/https.c behind CENDELE_TESTING. Prove late dispatch and actual wait, release and exhaustion. Keep real SQLite, existing busy and agent limits, over-one-second lock and recovery proof.

## Verification

Prove failure first. Keep automated positive and negative controls for changed selection behavior. Verify the US-05 matrix including boundary and failure cases with `python scripts/check.py HUB-02`, `python scripts/check.py PAIR-01`, `python scripts/check.py GROUP-01` and `python scripts/docs/check_knowledge_base.py`, all exit 0. Record counts, failures, skips, cleanup and elapsed time. Coordinator repeats on combined Gate 1 via `python scripts/check.py all`, verifies affected live journeys per the matrix, then runs independent review.

## Resources

Use the isolated worktree and its own Docker image tags, random ports and disposable volumes. Never share a selector in the same checkout. No queue needed for unique tags. Bound waits and clean up only your own disposable outputs after consumers exit. Coordinator owns integrated evidence and worktree removal.

## Documents to update

none. Shared playbook and engineering docs belong to runner ticket.
