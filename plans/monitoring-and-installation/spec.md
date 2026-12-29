# Monitoring and agent removal

## Problem & Destination

[Investigation](investigation.md) settled three independent changes. Consolidate inconsistent agent purge behavior, assign each observation slot once, and decide listener transitions independently of network reads. D3 and D5 already reflect current behavior.

## User Stories

- **INST-01** As an administrator I can remove an agent through any supported installer, keep shared groups and unrelated accounts, and retry a purge if a busy managed account cannot be removed.
- **GROUP-01** As an administrator I see competing evidence affect a match when its second becomes live. Earlier totals stay tied to the evidence and decisions for that second.
- **FIND-01** As an administrator I see each serving endpoint once when local addresses or listeners change. I can distinguish a real outage from a service moving to a different address.

## Architectural & Behavioral Decisions

- A1. Keep the public installer commands and deterministic outputs of [ADR 1102](../../docs/adr/1102-release-packaging-and-distribution.md). Share one POSIX removal policy across manual removal, the standalone agent installer, the tarball uninstaller and Debian postrm. Keep checkout scripts directly runnable with their repository policy. Inline that policy during packaging and fail closed on missing or ambiguous inclusion points. A release must never source a neighboring download. Keep method-specific dispatch, package lifecycle, custom unit protection, force semantics, ownership and symlink checks. Uninstall keeps data. Purge removes managed state only. Preserve accounts without valid ownership or dedicated service identity and groups with other primary or supplementary members. Failed managed-account deletion must surface an error, exit nonzero and retain the root-owned marker so a retry through the same command can finish. No claim of transactional rollback of removed files.
- A2. [History](../../docs/adr/0003-receipt-time-window.md) computes the anchor and passes its slot via the staged derivation hook. Keep receipt time for freshness and [source order](../../docs/adr/0007-service-counter-identity.md) for rate derivation. One deterministic Membership transition handles admission and time advancement, processing due slots once in order, producing live state and exact-slot revisions. Isolate persistence and HTTP effects. Honor [match evidence](../../docs/adr/0006-membership-evidence.md) and [choice lifetime](../../docs/adr/0800-durable-match-choices-and-revision-concurrency.md), including future projections, re-anchoring, late reports, restart and choices made during existing competition. Evaluate live admissions at receipt, same-slot decisions at the earlier of receipt and slot end, and promotions at the later of slot start and applicable receipts. Capture revisions before later transitions evict the evidence.
- A3. Within the [native adapter](../../docs/adr/1100-blood-ffi-ssr-stack.md), derive a bounded listener transition from prior state and [local evidence](../../docs/adr/0005-bounded-local-discovery.md) before HTTP reads. Decide representatives, cache transfer or reset, generation rotation and retry before acquisition when determined by listener evidence. Keep response-dependent decisions after reads. Preserve the eight-binding limit, incomplete per-family scan fallback, peer withdrawal, specific listeners, deadlines, request counts and backoff. Test decisions without live sockets and verify the resulting observations through real HTTP integration.
- One wave. Ticket 01 owns agent packaging including CI syntax checks and INST-01, 02 owns Hub History and Membership plus hook wiring, GROUP-01, History and Membership Blood tests, 03 owns the agent discovery adapter and FIND-01. Use the existing owning ADRs for these refinements. Coordinator reconciles shared documentation and all cross-capability tests. Each ticket owns the paths in its documentation list, with registration/contracts.md reserved for 02.

## Story Verification Matrix

| Story ID | Automated Tests (Happy Path + Edge Cases) | Live E2E Check |
|---|---|---|
| INST-01 | `python scripts/check.py INST-01` exercises checkout uninstall, isolated release installer and tarball uninstaller, dpkg purge, primary and supplementary groups, ownership refusals, busy account and retry, keep, upgrade and reproducibility. `python scripts/docs/check_knowledge_base.py` exits 0. | `python scripts/live.py INST-01` installs, pairs, upgrades, removes and purges packaged releases in disposable containers. |
| GROUP-01 | `python scripts/check.py GROUP-01` includes pure Blood multi-slot ordered promotion and captured revisions, and covers late and held observations, promotion, clock jumps, matching decisions, conflicts, persistence and restart. LIVE-01, RATE-01 and VIEW-01 check jitter, source order and historical totals in `python scripts/check.py all`. `python scripts/docs/check_knowledge_base.py` exits 0. | `python scripts/live.py GROUP-01` exercises grouping, review, confirmation and a model change in Chromium. |
| FIND-01 | `python scripts/check.py FIND-01` exercises deterministic transitions and real listener selection, duplicate bindings, transfer, reset, retry, incomplete scans and recovery. RATE-01 checks counter continuity in `python scripts/check.py all`. `python scripts/docs/check_knowledge_base.py` exits 0. | `python scripts/live.py FIND-01` observes a real local service through change and withdrawal in Chromium. |

## Out of Scope

No new commands, external contracts, database formats, retention or collection budgets, release channels, remote actions, publication or physical cluster sweeps.
