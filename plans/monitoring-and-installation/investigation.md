# Investigation: Agent removal, observation slots and listener discovery

## Destination

Implementation scope is A1–A3. Keep Cendelë installations recoverable across removal methods (A1), make History the owner of observation slots (A2), and separate listener decisions from network I/O (A3). GROUP-01 (D3), ADR 1102 and INST-01 (D5) already describe the confirmed behavior.

## Decisions-so-far

- A1. Share one removal policy across manual, tarball, and Debian entry points. Bundle it into self-contained outputs at packaging time. Preserve shared groups. A failed managed-account deletion must return failure and retain the root-owned account marker for retry. A warning-only purge can conceal a remaining account. Independent policy copies already disagree.
- A2. Compute the slot once in History and pass it to Membership. One deterministic operation processes admissions and due slots and returns live changes and exact-slot revisions. Separate storage and HTTP effects. Recomputing the slot in each consumer risks timing drift. Preserve ADRs 0003, 0006, 0007 and 0800, including source-order counter derivation.
- A3. Derive listener selection, cache transfer or reset, generation rotation and retry from bounded evidence and prior state before HTTP acquisition. Keep native collection and the eight-binding limit under ADRs 0005 and 1100. Leaving these decisions inside the HTTP loop forces network setup to test each transition.
- D3. New conflicts invalidate choices when they become live. Existing competition does not invalidate a choice made against the same evidence. Rewriting history or pruning on early receipt contradicts GROUP-01.
- D5. Preserve public-only attestations and separate minor-series and global promotion. A backport can advance its minor tag without changing `latest`.

## Open decisions

None. The user confirmed the destination and decisions.

## Exploration & Evidence

- A1. `deploy/agent/{install-agent,uninstall}.sh` check group membership before deletion. `scripts/package.py::render_postrm` attempts to delete a surviving group and can clear the ownership record after a failed `userdel`. Both fixes `7acb2c8` and `eefdd5e` changed all three paths. Verify all entry points in INST-01, including the standalone tarball uninstaller, custom units, pre-existing accounts, ownership checks and retry.
- A2. `src/history/window.blood::record_history` and `src/membership/decisions.blood::admit_membership` both call `anchor_time(contact(id), ...)`. The `derive_history` hook in `src/access/registry.blood` lacks the assigned slot. `promote_membership` and `advance_membership` both enumerate due slots. Preserve different evaluation times for admission and promotion. Exercise late reports, clock jumps, restarts and historical totals in LIVE-01, GROUP-01, VIEW-01 and RATE-01.
- A3. `src/discovery/native/peers.c::apply_wildcards` sets flags consumed by three ordered passes in `discovery.c::acquire`. `src/discovery/local.blood` passes cache rotation to `inventory.blood`. Cover transfer, reset, retry, incomplete family scans and specific replacements in FIND-01 and RATE-01.
- D3. `tests/cases/GROUP-01.py` cases `test_future_pending_competing_head_revokes_only_at_assigned_slot` and `test_choice_saved_while_competing_survives_subsequent_reports` distinguish new evidence from known competition.
- D5. `.github/workflows/release.yml` gates both attestations on public visibility. `scripts/package.py::select_aliases` selects the newest stable patch per minor line independently of the newest stable version overall. Verify with INST-01.

Regression checks in this checkout passed on clean inputs and rejected each isolated change below.

| Suite | Deliberate change | Observed failure |
|---|---|---|
| FIND-01 | Ignore the last complete IPv6 scan during overflow | Six services appeared for four listeners. |
| GROUP-01 | Remove the saved-choice size check | The Hub started with a row one byte over 1 MiB. |
| INST-01 | Reuse a digest, select an attestation or skip a missing image | The platform command or expected refusal was wrong. |
| INST-01 | Allow a failed archive check, drop the agent check or promote on failure | The workflow contract rejected each bypass. |

## Out of scope

Keep public commands, wire formats, persistence schema, sampling budgets and release channels unchanged. No deployments, publication, physical cluster runs or changes to installed agents.
