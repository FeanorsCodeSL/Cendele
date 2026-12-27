# Fragment 08: Membership code defects and test-coverage gaps

Verified code defects and test-coverage gaps found in `membership` for `plans/documentation-findings/investigation.md`.

## Code defects

### Indefinite stale trap on offline or removed worker

- **Location:** `src/membership/decisions.blood:97-110,119-131`
- **Effect:** When a persisted `confirmed` or `dismissed` choice references a worker whose `MatchSource` is missing from `state.sources` (offline, never reported after restart, or evicted after 900 seconds) or older than `3,000 ms`, `retain_choice` returns `true` indefinitely and `apply_choices` forces the candidate into `status: "unresolved"`, `basis: "stale"`, `eligible: false`, `reviewable: false`. The deployment stays excluded from cluster totals and cannot be confirmed or dismissed through `/matches` until its service generation or primary model changes (or the missing worker returns with matching evidence).
- **Evidence:** `retain_choice` lines 105–108 return `true` whenever `state.sources.lookup(worker)` is `.None` or `!match_fresh(source, ms)`; `apply_choices` lines 124–129 match `choice.identity == candidate.identity` when `!matching_choice(choice, candidate)` and unconditionally overwrite `status = "unresolved"`, `eligible = false`, `basis = "stale"`, `reviewable = false`.

### Premature choice deletion from pending future observation

- **Location:** `src/membership/decisions.blood:155-169`
- **Effect:** When an observation arrives for a jitter-held future slot (`slot == receipt_ms / 1000 + 1`), `admit_membership` stores the incoming `MatchSource` in `state.pending` so live views remain unchanged until that second, yet clones `state` into `visible`, advances `visible` to `slot`, filters `state.choices` with `retain_choice(choice, visible, candidates, receipt_ms)`, and writes the pruned choice list to `/data/hub.db` immediately via `save_membership`. A saved administrator choice can therefore be deleted from live state and SQLite up to one second before the future observation becomes visible.
- **Evidence:** Lines 156–169 place `incoming` into `state.pending`, run `advance_membership(mut visible, slot)`, prune `state.choices` against `visible` and `candidates`, set `state.dirty = true`, and call `save_membership(mut state)`.

### Shared `/data/hub.db` opened without busy timeout

- **Location:** `src/membership/native/membership.c:29`
- **Effect:** `hub_membership_open` calls `sqlite3_open_v2(HUB_DB, ...)` without configuring `sqlite3_busy_timeout()` (default `0 ms`), matching the shared SQLite contention issue in `src/access/native/state.c:175`. Concurrent writers on `/data/hub.db` (such as `cendele hub renew` or registration/session writes) can cause immediate `SQLITE_BUSY`, failing startup closed in `hub_membership_open` or returning `503 Cannot save match.` in `hub_membership_save`.
- **Evidence:** `src/membership/native/membership.c:28-59` opens `HUB_DB` directly with `sqlite3_open_v2` and runs schema migration and `UPDATE membership SET choices=? WHERE id=1` with no busy timeout.

## Test-coverage gaps

1. **Rendered uncertainty basis text (`tests/cases/GROUP-01.py`, `tests/live/GROUP-01.py`):** `src/membership/assets/membership.js:7-14,89-91` maps `basis` (`partial`, `competing`, `stale`, `collecting`, `reciprocal`, `duplicate`, plus fallback) to user-facing explanation text with `" Excluded from totals."`, but neither automated nor live `GROUP-01` tests assert any rendered explanation sentence or `basis` value.
2. **Live browser dismissal flow (`tests/live/GROUP-01.py`):** `tests/live/GROUP-01.py:55,78` checks that `Dismiss match` is visible and clicks only `Confirm match`; dismissing a match in Chromium (and verifying `"Separate Spark"` participant cards and `"Decision saved."`) has no live browser test.
3. **Dismissed match survival across Hub restart (`tests/cases/GROUP-01.py`):** `Membership.test_confirmation_requires_fresh_evidence_after_restart_or_lapse` (`tests/cases/GROUP-01.py:194-214`) verifies restart and lapse recovery for `confirmed` choices only, not `dismissed` choices.
4. **Browser HTTP 409 conflict UI handling (`tests/live/GROUP-01.py`, `tests/cases/GROUP-01.py`):** `Membership.test_review_requires_an_administrator_and_a_current_revision` tests HTTP `409` responses at the HTTP API layer only; `src/membership/assets/membership.js:44-52` (rendering `"The evidence changed. Review the current match before deciding."` and splicing updated or `null` rows into the DOM) has no browser test.
5. **Startup fail-closed validation and `503` / overlapping-confirm limits (`tests/blood/membership/hub/matcher_tests.blood`, `tests/cases/GROUP-01.py`):** Corrupt `/data/hub.db` `user_version` or malformed `choices` rejection (`hub_membership_open`, `start_membership`), `> 256` choices (`503`), and confirming a candidate that overlaps an already-confirmed choice (`409` in `decide_match`) are not directly covered by automated tests.
