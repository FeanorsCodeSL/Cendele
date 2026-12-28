# Membership
[System specification](../README.md)

Corroborated worker grouping, three-tick match streaks, competing-endpoint detection, administrator match review, and persisted match choices. Read this to locate membership behavior, entry points, and verification paths. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

The Hub-only membership feature (`src/membership/**`): peer socket corroboration against reported interface addresses, three-tick match streaks, competing-endpoint detection, same-slot peer history revision, service eligibility signaling for cluster totals, the overview `#membership` panel, the `/matches` review screen, the confirm and dismiss HTTP endpoints, and persisted administrator choices in `/data/hub.db`.

## How it behaves

- Each fresh serving Spark reports available serving endpoints, while each worker reports a local worker process signal on an established coordination socket toward a serving Spark's reported interface address ([Worker corroboration and matching](matching.md)).
- Unique fresh address ownership, reversed coordination socket tuples, and three consecutive identical source ticks produce an `inferred` group automatically; serving endpoints without linked workers remain `independent` and eligible ([Worker corroboration and matching](matching.md)).
- Incomplete corroboration, streak collection, stale linked workers, contradictory runs on one endpoint, or overlapping heads or endpoints leave a candidate `unresolved` and excluded from totals (`eligible: false`); a candidate is `reviewable: true` only when `status` is `unresolved`, at least one fresh linked worker is present, no linked worker is stale, no duplicate conflicting service shares the endpoint, and no retained choice is awaiting fresh participant evidence ([Worker corroboration and matching](matching.md), [Review and apply a worker match](review.md)).
- Rows with `status` of `independent`, `inferred`, `confirmed`, or `dismissed`, as well as `unresolved` rows with no fresh linked workers, a stale linked worker, a duplicate conflicting endpoint, or a retained choice downgraded to `stale`, carry `reviewable: false` and expose no confirm or dismiss actions ([Worker corroboration and matching](matching.md), [Review and apply a worker match](review.md)).
- Confirming or dismissing a reviewable candidate requires an authenticated administrator session, valid origin and CSRF token, and the current opaque `revision`; valid choices persist in `/data/hub.db` through the shared SQLite busy timeout and reapply after a Hub restart or lapse only when fresh evidence matches the same deployment identity, evidence digest, and worker set ([Review and apply a worker match](review.md)).
- Admitting a report evaluates membership at that observation's monotonic slot, holds future-anchored observations without pruning live saved choices until their assigned second arrives, revises peer points at the identical slot without altering earlier history, and signals eligibility via the `@membership` sentinel on `history_eligible` so [Inference](../inference/performance.md) sums only eligible deployments ([Worker corroboration and matching](matching.md), [Review and apply a worker match](review.md)).

## Where to change it

| Change | Start in |
|---|---|
| Package declaration | `src/membership/package.blood` |
| Hub build manifest, dependencies, and hook wiring | `src/membership/feature.json` |
| Native SQLite and cache FFI declarations | `src/membership/membership.ffi` |
| Address ownership, socket corroboration, streaks, and competition | `src/membership/matcher.blood` |
| Choice retention, overlay, eligibility, admission, and HTTP decision logic | `src/membership/decisions.blood` |
| Overview `#membership` markup, `/matches` HTML shell, and route dispatch | `src/membership/review.blood` |
| `/data/hub.db` `user_version` 1→2 migration, choice storage, and volatile cache | `src/membership/native/membership.c` |
| Browser rendering for `#membership` and `/matches`, and action submission | `src/membership/assets/membership.js` |
| Layout and status styling for `#membership` and `/matches` | `src/membership/assets/membership.css` |

## Source and verification

See the [product contract](stories/review.md) for user-facing acceptance criteria and the [verification playbook](../../agents/verify.md) for runnable Gate 1 and Gate 2 commands.

| Behavior | Implementation | Tests |
|---|---|---|
| [Worker corroboration and matching](matching.md) | `src/membership/matcher.blood`, `src/membership/decisions.blood`, `src/membership/feature.json` | `tests/blood/membership/hub/matcher_tests.blood`, `tests/cases/GROUP-01.py`, `tests/cases/VIEW-01.py`, `tests/cases/RATE-01.py` |
| [Review and apply a worker match](review.md) | `src/membership/review.blood`, `src/membership/decisions.blood`, `src/membership/native/membership.c`, `src/membership/membership.ffi`, `src/membership/assets/membership.js`, `src/membership/assets/membership.css`, `src/membership/package.blood` | `tests/cases/GROUP-01.py`, `tests/live/GROUP-01.py`, `tests/support/membership.py` |

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| Same-name deployments and unmarked links stay independent without joining | Send three ticks with identical model names or unmarked sockets and check `independent` rows with distinct IDs | `tests/cases/GROUP-01.py` (`Membership.test_same_name_and_unmarked_links_do_not_join_independent_services`), `tests/blood/membership/hub/matcher_tests.blood` (`test "a worker signal on a different link cannot corroborate an unmarked connection"`) |
| Reversed ports, unique fresh address ownership, and three uninterrupted ticks are required for automatic inference | Send mismatched ports, duplicate address owners, skipped ticks, or session resets and verify `unresolved` until three consecutive matching ticks complete | `tests/cases/GROUP-01.py` (`Membership.test_wrong_port_and_skipped_ticks_break_reciprocal_agreement`), `tests/blood/membership/hub/matcher_tests.blood` (`test "duplicate interface owners cannot prove two workers from the same socket"`, `test "changing a display alias preserves the streak but a new session requires fresh agreement"`) |
| Competing heads revoke prior confirmations and preserve earlier historical slots, while choices saved after competition is visible persist across subsequent reports, Hub restarts in any reporting order, and brief worker lapses until the conflict or overlapped workers change, within the persisted `1 MiB` budget | Infer or confirm a group, introduce a competing head on a later tick, save a confirm or dismiss decision while competing, restart in both head-first and competitor-first orders, lapse and recover a saved worker, test a known competitor claiming a second worker during a lapse, backfill choices lacking stored conflicts on exact match, and enforce the `1 MiB` persisted choices cap | `tests/cases/GROUP-01.py` (`Membership.test_three_matching_ticks_then_a_second_head_preserve_the_inferred_slot`, `Membership.test_a_conflicting_head_revokes_the_previous_confirmation`, `PendingChoices.test_choice_saved_while_competing_survives_subsequent_reports`, `PendingChoices.test_choice_saved_while_competing_recovers_after_worker_lapse`, `ConflictRetention.test_competing_choice_survives_restart_in_either_report_order`, `ConflictRetention.test_known_competitor_claiming_second_worker_during_lapse_revokes_choice`, `ConflictRetention.test_legacy_persisted_choice_backfills_conflicts_on_exact_match`, `ConflictRetention.test_persisted_choices_enforces_one_mib_startup_budget`), `tests/blood/membership/hub/matcher_tests.blood` (`test "compact conflict bitmasks isolate per-worker overlaps and stay within startup budget"`) |
| Stale workers, contradictory endpoints, and pending future slots cannot produce eligible or reviewable matches or prune live saved choices before their assigned second | Evaluate stale workers, duplicate conflicting services, future-slot pending entries with live confirmed/dismissed choices, stale-worker competing-head promotion, intervening slot reconciliation, and expired sources | `tests/blood/membership/hub/matcher_tests.blood` (`test "a stale worker blocks an otherwise fresh deployment and cannot be confirmed"`, `test "equivalent bindings collapse while contradictory runs on a binding cannot count"`, `test "a pending model cannot affect the deployment until its assigned second"`, `test "the volatile membership cache drops an expired source even without further reports"`), `tests/cases/GROUP-01.py` (`Membership.test_expired_peer_addresses_do_not_block_new_workers`, `PendingChoices.test_future_pending_model_change_keeps_live_choice_until_its_slot_and_survives_restart`, `PendingChoices.test_future_pending_competing_head_revokes_only_at_assigned_slot`, `PendingChoices.test_pending_competing_head_revokes_confirmation_even_when_another_worker_is_stale`, `PendingChoices.test_intervening_competing_head_reconciles_pending_future_point_on_promotion`, `PendingChoices.test_pending_change_prunes_saved_choice_even_after_clock_jump`) |
| Only eligible deployments contribute once to cluster totals without rewriting earlier history | Confirm an unresolved match, replace its generation, and check live and historical inference totals | `tests/cases/VIEW-01.py` (`SharedTimeline.test_confirmation_and_replacement_do_not_rewrite_historical_totals`), `tests/cases/RATE-01.py` (`Performance.test_aliases_and_independent_runs`) |
| Review actions enforce authentication, origin, CSRF, and current revision, rejecting missing revisions with HTTP 400 and stale revisions or withdrawn proposals with HTTP 409 | Submit unauthenticated, cross-origin, forged-CSRF, missing-revision, stale-revision, and absent-proposal requests | `tests/cases/GROUP-01.py` (`Membership.test_review_requires_an_administrator_and_a_current_revision`) |
| Persisted confirmations require fresh matching evidence after restart or lapse and invalidate on model or generation change; dismissals stay separate until evidence changes; brief `/data/hub.db` locks wait instead of failing review persistence and recover cleanly after timeout exhaustion | Restart the Hub, lapse 10 seconds, change generation or model, dismiss then alter participant evidence, and exercise confirm and dismiss across brief SQLite write locks and timeout exhaustion | `tests/cases/GROUP-01.py` (`Membership.test_confirmation_requires_fresh_evidence_after_restart_or_lapse`, `Membership.test_dismissal_keeps_workers_separate_until_the_evidence_changes`, `Membership.test_match_decision_waits_through_brief_database_lock`), `tests/live/GROUP-01.py` (`main`) |

## Surface

| Entry point | Authorization | Side effects | Response |
|---|---|---|---|
| `GET /matches` | Authenticated administrator session (`303` redirect to `/login` when unauthenticated) | None | `200 text/html; charset=utf-8` (`Cache-Control: no-store`) rendering Review match with `/assets/snapshot.js`, `/assets/membership.js`, and `/assets/membership.css` |
| `POST /api/v1/matches/{id}/confirm` | Authenticated administrator session, matching `Host`/`Origin`, valid `csrf` token (`401` unauthenticated, `403` invalid origin, form, or CSRF) | Validates `{id}` and `revision`, persists a `confirmed` choice in `/data/hub.db`, and refreshes the volatile cache | `200 application/json` with updated `Membership`; `400` missing or >256-byte revision; `404` invalid `{id}`; `409 application/json` with current `Membership` or `null`; `503` on >256 choices or write failure |
| `POST /api/v1/matches/{id}/dismiss` | Authenticated administrator session, matching `Host`/`Origin`, valid `csrf` token (`401` unauthenticated, `403` invalid origin, form, or CSRF) | Validates `{id}` and `revision`, persists a `dismissed` choice in `/data/hub.db`, and refreshes the volatile cache | `200 application/json` with updated `Membership`; `400` missing or >256-byte revision; `404` invalid `{id}`; `409 application/json` with current `Membership` or `null`; `503` on >256 choices or write failure |

The overview `#membership` summary panel renders on `GET /` ([Access surface](../access/README.md#surface)), and the top-level and per-point `membership` JSON arrays are returned on `GET /api/v1/snapshot` ([Registration surface](../registration/README.md#surface)).

## Architectural decisions

- [Require corroboration before grouping workers](../../adr/0006-membership-evidence.md)
- [Persist match choices in Hub storage with revision checks and provider sentinel](../../adr/0800-durable-match-choices-and-revision-concurrency.md)

## Topics

- [Worker corroboration and matching](matching.md): Reported address ownership, socket corroboration, three-tick streaks, competing endpoints, eligibility, and snapshot schema.
- [Review and apply a worker match](review.md): Overview `#membership` panel, `/matches` review UI, confirm and dismiss validation, choice retention, and `/data/hub.db` persistence.
