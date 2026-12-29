# Assign the observation slot once
Status: Doing
Branch: mon-observations
Blocked by:
Story: GROUP-01

## Scope

Own src/history/window.blood, src/access/registry.blood, src/membership/{feature.json,decisions.blood} and other required Hub-side hook consumers, tests/blood/{membership,history}/hub, tests/cases/GROUP-01.py. Pass slot from record_history to staged derive_history/admit_membership. Keep rate calculation source ordered. Consolidate time advancement and admission as a deterministic transition that produces live state and exact-slot revisions. Isolate side effects, avoid extra full-window copies and duplicate due-slot loops. Preserve projections, distinct evaluation times, historical evidence, durable choices, conflict handling and revision checks. Exercise deterministic admission, held reports, late reports, simultaneous promotion, clock jumps, restarts and historical totals. Run LIVE-01 after GROUP-01, using python scripts/check.py LIVE-01. Coordinator runs VIEW-01 and RATE-01. Use pure Blood tests for multi-slot chronological advancement and captured precise revisions before expiry. Apply spec admission, reconciliation and promotion clocks.

## Verification

Run the GROUP-01 matrix checks with python -B scripts/check.py GROUP-01 and python -B scripts/docs/check_knowledge_base.py. Confirm exact tests ran. Run any additional focused selector in Scope sequentially. Coordinator runs python -B scripts/check.py all (all 12 suites, Blood builds and native tests, Compose, checker), static CI checks and python -B scripts/live.py for INST-01, GROUP-01, FIND-01 separately after integration. See ../spec.md.

## Resources

Only this worktree. Private checkout-scoped tags and .artifacts, random ports and disposable containers. One selector at a time per worktree. Never touch other checkouts' tags or existing services. No exclusive wait anticipated. Report contention after 120s without disturbing others. Bound focused checks to 15 min each, diagnose failures. Use PYTHONUTF8=1, PYTHONDONTWRITEBYTECODE=1, BUILDKIT_PROGRESS=quiet and clear PSModulePath for child Windows PowerShell when running selectors. Clean proven owned scratch after consumers exit. Parent handles worktree and tag cleanup. Report focused timing, outputs, tests, commit and git diff --name-only starting-tip...HEAD. No other workflows or actors.

## Documents to update

docs/adr/0003-receipt-time-window.md, docs/adr/0006-membership-evidence.md, docs/specification/{history/README.md,history/window.md,membership/README.md,registration/contracts.md,membership/matching.md,membership/review.md,membership/stories/review.md}. Update affected hook and review topics if impacted. Preserve existing GROUP-01 and LIVE-01 behavior.
