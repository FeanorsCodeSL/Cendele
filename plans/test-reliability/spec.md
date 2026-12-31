# Reliable test results before tagging

## Problem & Destination

The [investigation](investigation.md) records the release risk. A slow observer can fail a correct run, and the first failing suite hides later results. Audit all 18 contracted suites and local browser checks. Fix demonstrated test faults and retain evidence of every independent suite outcome. Start at `e0c5595` with all four preceding repairs.

## User Stories

- **US-01** As a maintainer I can see every suite that failed in one full run and tell whether the commit I intend to tag passed.
- **US-02** As a maintainer I can tell delayed observation from missing hardware reports, duplicated work or incorrect fallback.
- **US-03** As a maintainer I can trust discovery checks when listeners start in different orders or a model refresh is observed late.
- **US-04** As a maintainer I can verify the readings for the intended second, even when the browser sees reports one at a time or takes time to open.
- **US-05** As a maintainer I can tell that a database operation actually encountered a lock when testing contention.

## Architectural & Behavioral Decisions

These are verification outcomes under existing product contracts. Keep the 18 story IDs, mappings and checks. No new product story, production behavior, release workflow or published interface. Follow [staging](../../docs/adr/1101-single-role-feature-staging.md), [packaging](../../docs/adr/1102-release-packaging-and-distribution.md), [clock](../../docs/adr/0003-receipt-time-window.md), [driver](../../docs/adr/0012-spark-driver-layouts.md) and [engine](../../docs/adr/0013-engine-discovery.md) decisions.

After shared setup, deterministic `all` must run every selected suite once in order, stream diagnostics, summarize all failed IDs and exit nonzero if any failed. Shared failures, launch failures and interrupts stop immediately. Preserve single-story and live behavior, including evidence validation. Document verifying green full CI for the exact commit before tagging.

Require a failing control before each repair and negative cases that still detect real faults. Use event, identity and history evidence independent of the value under test. Keep strict deadlines, ordered reports, intentional gaps and real integration boundaries. Preserve warning behavior for stopped engines. Leave unproven hypotheses unchanged and report remaining risks.

Keep permanent deterministic controls for new selection rules within the relevant existing suites. The lock ticket may observe entry into SQLite's busy handler under `CENDELE_TESTING` only. Synchronize with the Hub timer so background pairing maintenance cannot signal a request. Release builds must have no signal. Test the real lock, including the over-one-second wait inside the 1500 ms budget. Distinguish Docker startup from request time. The runner ticket owns all shared documentation, final integration reconciliation, and audit of the other seven suites and their live journeys. Give each worktree distinct Docker tags. Run affected local journeys based on actual use of changed helpers, including transitive uses. No live journey calls the test-only lock holder.

## Story Verification Matrix

Each row requires `python scripts/docs/check_knowledge_base.py` exit 0. Coordinator runs `python scripts/check.py all`. Commands in the middle column use `python scripts/check.py <ID>` separately. Repeat affected checks on integration. Live commands use `python scripts/live.py <ID>` with production builds and fresh evidence.

| Story ID | Automated Tests (Happy Path + Edge Cases) | Live E2E Check |
|---|---|---|
| US-01 | Runner controls covering clean exit, two failures with later success, setup error, interrupt, single and live exits. INST-01 workflow checks. Exercise the Windows Docker shim in a non-ASCII path. | n/a — covered by automated tests |
| US-02 | HOST-01 and HOST-02. Late polls, missing and out-of-order reports, counter transitions, withheld and fresh power, uninterrupted fallbacks and exact trial boundary. | Affected local journeys if shared live fixtures change |
| US-03 | FIND-01 and FIND-02. Initial and late polls, incorrect cadence, wrong listener and address family, cold proxy, stable refusal and replacement. | FIND-02 for shared engine fixtures, FIND-01 if affected |
| US-04 | VIEW-01, VIEW-02, LIVE-01 and LIVE-02. Partial then complete same-second reports, genuine omissions, wrong reports, 900-slot eviction and delayed setup. | LIVE-02 capture the first rendered missing, stale and offline transitions even on a delayed poll. LIVE-01 two tabs before and after eviction and restart, affected VIEW journeys if shared code changes |
| US-05 | HUB-02, PAIR-01 and GROUP-01. Check delayed request start, actual contention, release and exhaustion. Retain status, latency and persistence contracts. | n/a — covered by automated tests |

## Out of Scope

No product changes, dashboard cleanup, integration service changes, test suppression, blanket retries, relaxed limits, CI sharding, remote operations, publication or physical cluster sweeps. Report real product failures separately.
