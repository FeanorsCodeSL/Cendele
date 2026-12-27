# Review and apply a worker match
[Membership](README.md) · [System specification](../README.md)

The [membership decision](../../adr/0006-membership-evidence.md) governs how the Hub interprets [local evidence](../discovery/models.md).

## Evaluate a candidate

1. Compare registered interface addresses and established coordination sockets, including interfaces separate from the management network. A head needs a serving endpoint. A worker needs a local worker signal and a link identifying a registered counterpart.
2. Require one head, reversed socket tuples and agreement for three consecutive ticks. Names and links alone cannot create a group. Keep unresolved services separate and exclude them from totals.
3. Identify the service with `agent ID|endpoint|generation`. Preserve the match with its [historical point](../history/window.md). When a match becomes uncertain, withhold its contribution immediately.

## Review evidence

1. Open `/matches` in an authenticated administrator session. Compare the candidate and the current evidence.
2. Submit the displayed evidence revision with the confirmation or dismissal. A changed revision returns HTTP 409 with the current evidence. Review it before submitting again.
3. Restore a saved decision only after fresh evidence supports the same head, model, service generation and participants. A dismissal keeps the candidate separate until the evidence changes.

## Snapshot and actions

`membership` is an array on the snapshot and each plotted point. Each entry has a stable `id` for the head and endpoint, an opaque `revision`, the `head` agent ID, `endpoint`, `generation`, `model`, `workers` agent IDs, `status`, `eligible`, `basis` and `reviewable`. The possible states are `independent`, `unresolved`, `inferred`, `confirmed` and `dismissed`. The `history_eligible` hook appends `@membership` followed by eligible service identities. A provider with an empty set is distinct from an absent provider.

Offer the two actions only on a reviewable unresolved entry. `basis` distinguishes a partial observation, competing heads, a stale participant, a streak still being collected, reciprocal evidence, duplicates or an independent deployment.

Send `csrf` and `revision` as form fields to `POST /api/v1/matches/{id}/confirm` or `POST /api/v1/matches/{id}/dismiss`. A successful action returns the revised entry. A missing revision returns 400. A conflict returns the current entry or null when the proposal is absent.

## Keep decisions separate from observations

The Hub adds a singleton `membership` table to the registration database, advancing `user_version` from 1 to 2 in a transaction. Store participant IDs, evidence and identity digests and the administrator choice. Keep the observed sockets and streaks in memory only. Refuse an unreadable or malformed choice set at startup.
