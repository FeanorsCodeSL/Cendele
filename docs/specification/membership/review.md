# Review and apply a worker match
[Membership](README.md) · [System specification](../README.md)

Owns the overview `#membership` summary panel, the `/matches` review screen, HTTP validation for `confirm` and `dismiss` actions, saved-choice retention and overlay, and `/data/hub.db` persistence in `src/membership/review.blood`, `src/membership/decisions.blood`, `src/membership/native/membership.c`, and `src/membership/assets/membership.{js,css}`. Read this when changing match review presentation, conflict rules, or choice storage.

## Overview panel and `/matches` review UI

1. On `GET /`, `membership_panel()` (`src/membership/review.blood`) injects `<section id="membership" hidden>`, `<div data-matches>`, `<a href="/matches">Review match</a>`, `/assets/membership.css`, and `/assets/membership.js` via `overview_panels`.
2. On `GET /matches`, `review_match(csrf)` returns `200 text/html; charset=utf-8` inside the authenticated page shell (`top_bar(csrf)`), providing `<a href="/">← Overview</a>`, `<p role="status"></p>`, `<div data-matches>`, `<template id="match-controls">` (Confirm match and Dismiss match forms), `/assets/snapshot.js`, and `/assets/membership.js`.
3. `src/membership/assets/membership.js` re-renders on `cendele:snapshot`, `cendele:history`, and `cendele:selection`, and disables all action buttons on `cendele:disconnected`:
   - In live view (`state.history?.selected == null`), it reads `state.snapshot.membership`. When a historical second `slot` is selected, it flattens `state.history.point(agent.id, slot)?.membership` filtered to `row.head === agent.id` so each service appears once.
   - It excludes all rows where `row.status === "independent"`. On `/`, `#membership` remains `hidden` when no non-independent rows remain; on `/matches`, an empty list displays `"No worker matches to review."`.
   - Each card displays `model || "Model name unavailable"`, a capitalized status label, and `head · endpoint`. For `inferred` and `confirmed` rows it displays `"Workers · ..."`. On `/matches`, non-empty `unresolved` and `dismissed` rows render separate `.match-peers` `<article>` cards labeling the serving Spark `"Serving Spark"` and each worker `"Possible worker"` (`unresolved`) or `"Separate Spark"` (`dismissed`).
   - For `unresolved` rows, it appends `" Excluded from totals."` to the `basis` message: `partial` (`"A worker reported a link that both Sparks haven't verified."`), `competing` (`"The evidence points to more than one serving endpoint."`), `stale` (`"Waiting for fresh readings from all participants."`), `collecting` (`"Checking for three consecutive matching readings."`), `reciprocal` (`"The Sparks reported matching connections three times."`), `duplicate` (`"The same endpoint reported conflicting services."`), or fallback `"The worker evidence is incomplete."`.
   - Confirm and Dismiss forms render only on `/matches` when `row.status === "unresolved"` and `row.reviewable === true`. Buttons stay disabled while a request is in flight (`pending`) or while `!state.connected`.
4. Submitting a form sends `POST /api/v1/matches/{id}/{confirm|dismiss}` with `application/x-www-form-urlencoded` fields `csrf` and `revision`:
   - `401` redirects to `/login` via `location.replace("/login")`.
   - `200` displays `"Decision saved."`, tracks `savedRevision` (clearing the status text once that revision leaves the view), and replaces the matching row in `state.snapshot.membership`.
   - `409` displays `"The evidence changed. Review the current match before deciding."` and replaces the row with the returned JSON object (or removes it when the body is `null`).
   - Any other failure displays `"Could not verify the decision. Check the current match before trying again."`.

## HTTP validation and conflict handling

1. Before `admin_request` invokes `membership_request`, `src/access/session.blood` and `src/access/native/https.c` enforce `Host`/`Origin` validation (`403`), session cookie authentication (`303` to `/login` for `GET /matches`; `401` for `POST` or `/api/*`), `application/x-www-form-urlencoded` body limits (`1..=8192` bytes, no NUL, no `%00`, no duplicate keys; `403`), valid session `csrf` token (`403`), and `Cache-Control: no-store` ([Browser requests and sessions](../access/sessions.md)).
2. `membership_request(path, csrf)` serves `GET /matches` and dispatches `POST /api/v1/matches/{id}/confirm` and `POST /api/v1/matches/{id}/dismiss`. The `{id}` segment must be exact 64 lowercase hexadecimal characters (`is_hex(parts[4], 64)`) and the path must have 6 slash-delimited segments ending in `confirm` or `dismiss`; any mismatch returns `false` so the Hub replies `404 Not found.`.
3. `membership_request` reads `form.revision` with a 256-byte cap (`field("form.revision", 256)`). A missing or oversized (>256 bytes) value yields `""`, and `decide_match` replies `400 text/plain; charset=utf-8` (`"A match revision is required."`).
4. `decide_match` computes `current_matches(history_now_ms())` and searches for `row.id == id`. When no candidate has that `id`, it replies `409 application/json` with body `null`.
5. When a matching candidate exists, `decide_match` replies `409 application/json` with the current `Membership` JSON object if any of the following hold:
   - `!row.reviewable`
   - `row.revision != revision`
   - `row.status != "unresolved"`
   - `status == "confirmed"` and another persisted `confirmed` choice matches a current candidate `other` where `overlapping_matches(row, other.row)` is `true`
6. Otherwise `decide_match` replaces any existing `MatchChoice` for `id` with the new choice (`id`, `head`, `identity`, `evidence`, `workers`, `status`, `conflicts` as `.Some(...)` holding sorted compact `"<24-hex-identity-prefix>:<overlap-bitmask>"` entries for overlapping candidates visible at decision time where bit `0` marks `head` overlap and bits `1..=workers.len()` mark each corresponding worker in `workers`, and `rivals` holding the sorted unique 64-hex agent IDs of overlapping candidates' heads and workers outside `{head} ∪ workers`). If `conflicts.len() > 255`, `rivals.len() > 31`, `choices.len() > 256`, the encoded JSON exceeds `1,048,576` bytes (`1 MiB`), or `Hub.membership_save` returns `false`, it replies `503 text/plain; charset=utf-8` (`"Cannot save match."`).
7. On success, `decide_match` clears `state.dirty`, updates the volatile cache via `Hub.membership_cache`, recomputes `current_matches(ms)`, and replies `200 application/json` with the updated `Membership` row.

## Choice matching, retention, and overlay

- `matching_choice(choice, candidate)` returns `true` only when `choice.identity == candidate.identity`, `choice.evidence == candidate.evidence`, `choice.workers == candidate.row.workers`, and `candidate.row.reviewable == true`.
- `retain_choice(choice, state, candidates, ms)` determines which saved choices remain valid against live observations:
  - When a candidate shares `choice.id`: retains the choice if `matching_choice` holds (preserving a decision explicitly saved against the current evidence, including competing evidence); otherwise drops the choice if `candidate.identity != choice.identity` (model or service generation changed), or if `choice.conflicts` is `.Some(known)` and any other candidate `other` overlaps `choice.head` or `choice.workers` with an `overlap_mask` not covered by `known` for `other.identity`'s 24-hex tag (so newly introduced competitors, changed competitor identities, or an existing competitor newly contesting an additional worker revoke the choice even when another saved worker is stale); drops it if any worker in `candidate.row.workers` is not in `choice.workers`; retains it if any worker in `choice.workers` or any rival participant in `choice.rivals` is absent from `state.sources` or not fresh (`!match_fresh`) — preserving a decision saved against an unchanged conflict across a brief lapse or any Hub restart reporting order until fresh matching evidence returns (while pruning it as soon as all saved workers and rivals are fresh and do not match); otherwise drops it.
  - When no candidate shares `choice.id` (for example after restart or head silence): checks every current candidate's `overlap_mask` against `choice.conflicts`, dropping the choice on any overlap when `choice.conflicts` is `.None` or uncovered by `.Some(known)`, and otherwise retaining it until fresh matching evidence returns.
- Live `state.choices` (and `/data/hub.db`) are pruned only against live observations:
  - When `admit_membership` admits an observation at `slot <= receipt_ms / 1000`, `prune_choices` filters `state.choices` against live `state` and `candidates` at `receipt_ms`, setting `state.dirty = true` when any choice is removed. When a surviving choice with `conflicts == .None` matches a candidate via `matching_choice`, `prune_choices` backfills its `conflicts` (`Option.Some(...)`) and `rivals` (subject to the `<= 255` conflicts, `<= 31` rivals, and `1,048,576`-byte persisted budgets) and sets `state.dirty = true` so upgraded databases gain per-worker conflict and rival tracking on the first exact match.
  - When `admit_membership` holds a future-anchored observation (`slot > receipt_ms / 1000`) in `state.pending`, live `state.choices` and `/data/hub.db` are left untouched; `filter_choices` computes a local `effective` choice list against the slot-promoted `visible` clone solely to overlay the future point's `$.membership`.
  - Once `ms / 1000` reaches a pending observation's `slot`, `promote_membership` (invoked by `sync_membership` on `history_advanced`, `admit_membership`, `expire_membership`, and `current_matches`) promotes due pending entries in ascending slot order, runs `prune_choices` and `apply_choices` at `slot * 1000`, reconciles each promoted slot's `$.membership` via `history_revise`, and calls `save_membership` to persist any removed choices to `/data/hub.db`.
- `apply_choices(choices, mut candidates)` overlays surviving choices onto `match_candidates` output:
  - When `choice.id == candidate.row.id` and `matching_choice` holds, sets `status = choice.status` (`confirmed` or `dismissed`) and `eligible = true`.
  - When `choice.id == candidate.row.id`, `!matching_choice`, and `choice.identity == candidate.identity`, downgrades the candidate to `status = "unresolved"`, `basis = "stale"`, `eligible = false`, and `reviewable = false`. When a saved participant stays offline or evicted while `identity` is unchanged, `retain_choice` keeps the choice and `apply_choices` holds the candidate in this `stale` non-reviewable state.
  - Clears `reviewable = false` for every candidate with `status != "unresolved"`, then computes the final `Membership.revision`.

## Persistence and startup validation

1. At Hub startup (`start_features` hook), `start_membership()` calls `hub_membership_open()` (`src/membership/native/membership.c`), which opens `/data/hub.db` through `hub_open_database()` (`SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOFOLLOW`, sharing the SQLite busy timeout in [Hub trust and renewal](../access/hub.md#limits)).
2. `hub_membership_open()` reads `PRAGMA user_version` and fails closed unless the version is `1` or `2`. At version `1`, it runs one `BEGIN IMMEDIATE ... COMMIT` transaction creating `membership(id INTEGER PRIMARY KEY CHECK(id=1), choices TEXT NOT NULL CHECK(json_valid(choices))) STRICT`, inserting `(1, '[]')`, and advancing `PRAGMA user_version=2`.
3. `hub_membership_open()` reads `SELECT choices FROM membership WHERE id=1`, verifies `1 <= bytes <= 1048576` (`1 MiB`), and copies the JSON array into the volatile C heap buffer (`hub_membership_cache`).
4. `start_membership()` decodes `Vec<MatchChoice>` and fails closed (aborting Hub startup) if `choices.len() > 256`, any `choice.id` repeats, any of `id`, `head`, `identity`, or `evidence` is not 64 lowercase hex characters, `workers.len()` is outside `1..=31`, any worker is not 64 lowercase hex, repeats, or equals `choice.head`, `rivals.len() > 31`, any rival is not 64 lowercase hex, repeats, equals `choice.head`, or appears in `choice.workers`, `conflicts` is `.None` with non-empty `rivals`, `conflicts` is `.Some(list)` with `list.len() > 255`, empty `list` with non-empty `rivals`, or any entry failing `"<24-hex>:<mask>"` parsing (`1 <= mask <= 2^(workers.len()+1) - 1`) or repeating a tag, or `choice.status` is neither `"confirmed"` nor `"dismissed"`.
5. `start_membership()` caches the initial `MembershipState { choices }` in volatile memory with empty `sources` and `pending`. Observed sockets, addresses, and streaks stay exclusively in RAM. Whenever `retain_choice` removes a choice or backfills conflicts, `state.dirty` is set and `save_membership` writes `UPDATE membership SET choices=? WHERE id=1` (rejecting any payload `== 0` or `> 1,048,576` bytes in `hub_membership_save`, and retrying on `expire_membership` if a write fails).

## Limits

- `POST` form body limit: `8,192` bytes (`src/access/native/https.c`).
- `form.revision` read limit: `256` bytes (`src/membership/review.blood`); longer inputs read empty and return `400`.
- `{id}` path segment: exact `64` lowercase hexadecimal characters; non-matching routes return `404`.
- Persisted `choices` JSON blob size at startup and save: `1` to `1,048,576` bytes (`1 MiB`), enforced fail-closed in `hub_membership_open()` and `hub_membership_save()` and with `503` in `decide_match()`.
- Maximum persisted choices: `256` (enforced fail-closed at startup and with `503` in `decide_match`).
- Workers per persisted choice: `1` to `31`, each unique 64 lowercase hex and distinct from `head`.
- Persisted conflict entries per choice: `0` to `255` unique `"<24-hex>:<mask>"` entries (`1 <= mask <= 2^(workers.len()+1) - 1`), stored as `Option<Vec<str>>` (`.None` only for un-backfilled entries without `rivals`).
- Persisted rival participants per choice: `0` to `31` unique 64 lowercase hex agent IDs distinct from `head` and `workers` (empty when `conflicts` is `.None` or empty).
- Accepted SQLite `PRAGMA user_version` at startup: `1` (migrated atomically to `2`) or `2`; all other versions or corrupt payloads fail closed.
- Volatile C heap cache (`hub_membership_cache`) aborts on `realloc` failure and starts empty of observations after every Hub restart.

## Decisions

- [Require corroboration before grouping workers](../../adr/0006-membership-evidence.md)
- [Persist match choices in Hub storage with revision checks and provider sentinel](../../adr/0800-durable-match-choices-and-revision-concurrency.md)
