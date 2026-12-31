# Investigation: Reliable Cendelë tests before release

## Destination

Review all 18 Gate 1 suites, their shared fixtures and the local browser checks. Fix demonstrated timing and setup faults while preserving the behaviors each test protects. Make one full CI run identify every failing independent suite.

## Decisions-so-far

- **Scope** — Include local browser journeys. A CI-only pass would leave the same timing hazards in release verification. Reproduce each fault before changing its test and show that a real violation still fails. Report product defects separately.
- **Failure reporting** — For `python scripts/check.py all`, run each selected suite once after shared setup succeeds, keep individual diagnostics, summarize all failed IDs and return a failing status if any failed. Accept longer failing runs to avoid discovering one failure per push. Keep shared setup failures immediate and preserve single-suite, live and interruption behavior.
- **Publishing** — Document checking that full CI succeeded on the exact commit before tagging in `docs/agents/verify.md`. Keep release automation unchanged. This avoids a new dependency on historical run lookups or repeating the full suite on every tag.

## Open decisions

None. The user confirmed all three choices.

## Exploration & Evidence

- **GitHub** — Of 12 completed CI runs reviewed, 10 passed. [FIND-02 failed](https://github.com/FeanorsCodeSL/Cendele/actions/runs/52895132022) with port 8000 missing. [The repaired branch passed](https://github.com/FeanorsCodeSL/Cendele/actions/runs/52901035007) and [main timed out in HOST-02](https://github.com/FeanorsCodeSL/Cendele/actions/runs/52907928584) on the same Git tree `e52e060`. Baseline `e0c5595` includes the controlled trial clock, resilient forwarder and both GROUP live fixes. Verify those fixes remain present on the delivery base.
- **Runner** — Simulated subprocess exits in `scripts/harness.py` stopped after 3/18 or 7/18 suites respectively. Test multiple failures together, clean success and failed setup. CI invokes `check.py all`. The tag workflow selects only INST-01 from this suite alongside release-specific checks.
- **Controlled reproductions, separate from CI** — HOST-01 rejects observed ticks 1, 3, 4 despite complete stored history. FIND-01 rejects a correct 15-tick refresh observed one poll late. Check report history and the request journal. In `tests/support/engines.py` a listener at another address can satisfy FIND-02 readiness. Check the intended address and family.
- **Browser timing** — Partial and complete VIEW-02 snapshots at second 12 both pass the time check, yielding a gap or 30 tokens/s. Verify expected report identities before asserting values, including intentional gaps. Review VIEW-01 too. In live LIVE-01, 15 seconds of setup plus 885 seconds of waiting can legitimately evict the opening reading. Use Hub observation slots.
- **Risks to prove** — Preserve HOST-02 AC2 uninterrupted reports through frozen and unreadable driver fallback. Check HOST-01 counter updates, FIND-02 early retries and actual lock contention in PAIR-01, HUB-02 and GROUP-01. An unfinished request alone cannot establish contention.
- **Delivery proof** — Exercise delayed observers and deliberately broken inputs, repeat affected checks, run the integrated `python scripts/check.py all` and collect fresh evidence for affected local browser journeys. Update Engineering and the verification playbook per documentation governance.

## Out of scope

Production behavior changes, weaker assertions, skipped suites, blanket retries or timeout increases, physical cluster sweeps, remote changes and publication.
