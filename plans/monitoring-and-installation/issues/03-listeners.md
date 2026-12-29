# Separate listener decisions from acquisition
Status: Doing
Branch: mon-listeners
Blocked by:
Story: FIND-01

## Scope

Own src/discovery/native/{discovery.c,discovery.h,peers.c}, other required src/discovery files, tests/cases/FIND-01.py and discovery-specific tests. Before HTTP acquisition, separate deterministic bounded listener selection, cache handoff, rotation, reset and due/retry decisions from socket/HTTP effects. Preserve response-driven behavior, binding order, independent specific and v6-only listeners, cached incomplete scans, outage and generation continuity, no duplicate scrape and existing time/space budgets. Test the transition without network setup and keep real listener integration. Run RATE-01 after FIND-01 via python scripts/check.py RATE-01. Coordinate with parent before editing shared build or workflow files.

## Verification

Run the FIND-01 matrix checks with python -B scripts/check.py FIND-01 and python -B scripts/docs/check_knowledge_base.py. Confirm exact tests ran. Run any additional focused selector in Scope sequentially. Coordinator runs python -B scripts/check.py all (all 12 suites, Blood builds and native tests, Compose, checker), static CI checks and python -B scripts/live.py for INST-01, GROUP-01, FIND-01 separately after integration. See ../spec.md.

## Resources

Only this worktree. Private checkout-scoped tags and .artifacts, random ports and disposable containers. One selector at a time per worktree. Never touch other checkouts' tags or existing services. No exclusive wait anticipated. Report contention after 120s without disturbing others. Bound focused checks to 15 min each, diagnose failures. Use PYTHONUTF8=1, PYTHONDONTWRITEBYTECODE=1, BUILDKIT_PROGRESS=quiet and clear PSModulePath for child Windows PowerShell when running selectors. Clean proven owned scratch after consumers exit. Parent handles worktree and tag cleanup. Report focused timing, outputs, tests, commit and git diff --name-only starting-tip...HEAD. No other workflows or actors.

## Documents to update

docs/adr/0005-bounded-local-discovery.md, docs/specification/discovery/{README.md,models.md,peers.md,stories/models.md}. Preserve FIND-01 behavior. Coordinator owns shared engineering, navigation, verification and build changes if needed.
