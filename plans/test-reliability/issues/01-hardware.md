# Prove hardware sampling independently of observer speed

Status: Doing
Branch: test/reliability-hardware
Blocked by:
Mapped User Stories: US-02 in [spec](../spec.md).

## Scope

tests/cases/HOST-01.py, tests/cases/HOST-02.py, tests/support/hardware.py and only if needed tests/native/hardware/trial.c. Use stored history and independent sequence checks. Demonstrate and address power and counter fixture races, keep true missing reports failing. Check frozen and unreadable driver fallback, preserve 10s and uninterrupted readings including first sample. Test-only hardware fixtures only. No ungated production changes.

## Verification

Prove failure first. Keep automated positive and negative controls for changed selection behavior. Verify the US-02 matrix including boundary and failure cases with `python scripts/check.py HOST-01`, `python scripts/check.py HOST-02` and `python scripts/docs/check_knowledge_base.py`, all exit 0. Record counts, failures, skips, cleanup and elapsed time. Coordinator repeats on combined Gate 1 via `python scripts/check.py all`, verifies affected live journeys per the matrix, then runs independent review.

## Resources

Use the isolated worktree and its own Docker image tags, random ports and disposable volumes. Never share a selector in the same checkout. No queue needed for unique tags. Bound waits and clean up only your own disposable outputs after consumers exit. Coordinator owns integrated evidence and worktree removal.

## Documents to update

none. Existing HOST product criteria stand. Report any changed method names to coordinator.
