# Consolidate agent removal
Status: Doing
Branch: mon-removal
Blocked by:
Story: INST-01

## Scope

Own deploy/agent/install-agent.sh, deploy/agent/uninstall.sh, any required shared POSIX source there, scripts/package.py, tests/cases/INST-01.py. Share manual cleanup and purge ownership rules. Keep release installer, tarball uninstaller and postrm self-contained and deterministic. Keep source commands working. Never load an extra file beside a downloaded installer. Retain cross-method dispatch, custom-unit/force and symlink protection. Cover root-owned markers, pre-existing accounts, primary and supplementary group membership, busy managed account failure and idempotent retry via the same command after partial purge. Preserve package return status. Observe failures through real install/removal in isolated containers only. Write and demonstrate the failing regression before changing removal behavior. Never change workstation accounts or installations. Include .github/workflows/ci.yml shell syntax coverage for any new shell file. Prove checkout removal as well as running each release script in isolation and dpkg -P. Ensure inclusion failures cannot silently create an incomplete release.

## Verification

Run the INST-01 matrix checks with python -B scripts/check.py INST-01 and python -B scripts/docs/check_knowledge_base.py. Confirm exact tests ran. Run any additional focused selector in Scope sequentially. Coordinator runs python -B scripts/check.py all (all 12 suites, Blood builds and native tests, Compose, checker), static CI checks and python -B scripts/live.py for INST-01, GROUP-01, FIND-01 separately after integration. See ../spec.md.

## Resources

Only this worktree. Private checkout-scoped tags and .artifacts, random ports and disposable containers. One selector at a time per worktree. Never touch other checkouts' tags or existing services. No exclusive wait anticipated. Report contention after 120s without disturbing others. Bound focused checks to 15 min each, diagnose failures. Use PYTHONUTF8=1, PYTHONDONTWRITEBYTECODE=1, BUILDKIT_PROGRESS=quiet and clear PSModulePath for child Windows PowerShell when running selectors. Clean proven owned scratch after consumers exit. Parent handles worktree and tag cleanup. Report focused timing, outputs, tests, commit and git diff --name-only starting-tip...HEAD. No other workflows or actors.

## Documents to update

README.md, docs/adr/1102-release-packaging-and-distribution.md, docs/agents/verify.md, docs/specification/{access/hub.md,registration/README.md,registration/pairing.md,engineering/README.md,engineering/stories/install.md}. Cover the retry path in INST-01 AC3–4. Coordinator owns shared navigation and stories.md index (stable ID).
