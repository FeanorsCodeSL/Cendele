# Review ambiguous workers and preserve valid membership
[Membership](../README.md) · [User stories](../../stories.md)

Product contract for automatic worker grouping, competing Serving Spark detection, and administrator review of uncertain worker matches.

## User Stories

### Confirm workers and resolve uncertain matches

#### GROUP-01 — Confirm uncertain membership

**Story.** As the administrator, I want clear worker matches grouped automatically and uncertain workers shown separately for my confirmation, so that a shared model is counted once and independent copies stay separate.

- **AC1:** Given a Serving Spark and workers reporting matching coordination links on three consecutive readings, when the third matching reading arrives, then they are grouped automatically as an inferred match and included in totals, while independent copies of the same model, unmarked links, mismatched ports, two Sparks reporting the same address, or skipped readings stay separate or unresolved.
- **AC2:** Given a confirmed multi-Spark model and an independent model, when cluster totals are calculated, then each confirmed or independent deployment is counted once regardless of aliases or workers, while unresolved deployments are excluded from totals without changing earlier recorded totals.
- **AC3:** Given an inferred or confirmed group, when a second Serving Spark introduces competing evidence for a worker in that group, then both competing matches become unresolved and excluded from totals immediately, any earlier confirmation is revoked, and earlier recorded moments keep their original inferred membership.
- **AC4:** Given an uncertain worker match with incomplete evidence, when the signed-in administrator opens Review match, then the Serving Spark and possible workers appear on separate cards with confirm and dismiss controls; confirming groups the Sparks and includes the deployment in totals, and dismissing keeps the Sparks separate while including the deployment in totals until the evidence or participants change.
- **AC5:** Given a confirmed match, when the Hub restarts or reporting lapses, then the confirmation is not applied until fresh matching evidence arrives from all participants for the same deployment, and switching to a new model or service run clears the old confirmation and requires fresh review.
- **AC6:** Given an uncertain match whose deployment or evidence changes, resolves, or disappears while the administrator reviews it, when an action is submitted against the outdated match or without a valid signed-in Hub session, then the submission is refused and a conflict returns the current match (or none when the match is gone) without applying the decision.
- **AC7:** Given a deployment with a stale linked worker, contradictory model runs on the same serving address, an incoming service-run or competing-head change assigned to the next second, or an expired earlier group, when membership is evaluated, then a stale worker or contradictory run blocks grouping and cannot be confirmed, the next-second change does not replace the current candidate's visible run or delete a live saved match choice until its assigned second (and revokes it once that second arrives), and expired earlier Sparks age out so replacement Sparks can form a new group.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| GROUP-01 | AC1 | `tests/cases/GROUP-01.py` (`Membership.test_same_name_and_unmarked_links_do_not_join_independent_services`, `Membership.test_three_matching_ticks_then_a_second_head_preserve_the_inferred_slot`, `Membership.test_wrong_port_and_skipped_ticks_break_reciprocal_agreement`), `tests/live/GROUP-01.py` (`main`), `tests/blood/membership/hub/matcher_tests.blood` (`test "a worker signal on a different link cannot corroborate an unmarked connection"`, `test "duplicate interface owners cannot prove two workers from the same socket"`, `test "changing a display alias preserves the streak but a new session requires fresh agreement"`) |
| GROUP-01 | AC2 | `tests/cases/VIEW-01.py` (`SharedTimeline.test_confirmation_and_replacement_do_not_rewrite_historical_totals`), `tests/cases/RATE-01.py` (`Performance.test_aliases_and_independent_runs`) |
| GROUP-01 | AC3 | `tests/cases/GROUP-01.py` (`Membership.test_three_matching_ticks_then_a_second_head_preserve_the_inferred_slot`, `Membership.test_a_conflicting_head_revokes_the_previous_confirmation`, `PendingChoices.test_choice_saved_while_competing_survives_subsequent_reports`, `PendingChoices.test_choice_saved_while_competing_recovers_after_worker_lapse`) |
| GROUP-01 | AC4 | `tests/cases/GROUP-01.py` (`Membership.test_review_requires_an_administrator_and_a_current_revision`, `Membership.test_dismissal_keeps_workers_separate_until_the_evidence_changes`), `tests/live/GROUP-01.py` (`main`) |
| GROUP-01 | AC5 | `tests/cases/GROUP-01.py` (`Membership.test_confirmation_requires_fresh_evidence_after_restart_or_lapse`, `PendingChoices.test_choice_saved_while_competing_recovers_after_worker_lapse`), `tests/live/GROUP-01.py` (`main`) |
| GROUP-01 | AC6 | `tests/cases/GROUP-01.py` (`Membership.test_review_requires_an_administrator_and_a_current_revision`) |
| GROUP-01 | AC7 | `tests/blood/membership/hub/matcher_tests.blood` (`test "equivalent bindings collapse while contradictory runs on a binding cannot count"`, `test "a stale worker blocks an otherwise fresh deployment and cannot be confirmed"`, `test "a pending model cannot affect the deployment until its assigned second"`, `test "the volatile membership cache drops an expired source even without further reports"`), `tests/cases/GROUP-01.py` (`Membership.test_expired_peer_addresses_do_not_block_new_workers`, `PendingChoices.test_future_pending_model_change_keeps_live_choice_until_its_slot_and_survives_restart`, `PendingChoices.test_future_pending_competing_head_revokes_only_at_assigned_slot`, `PendingChoices.test_pending_competing_head_revokes_confirmation_even_when_another_worker_is_stale`, `PendingChoices.test_intervening_competing_head_reconciles_pending_future_point_on_promotion`, `PendingChoices.test_pending_change_prunes_saved_choice_even_after_clock_jump`) |
