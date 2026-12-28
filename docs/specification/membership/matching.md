# Worker corroboration and matching
[Membership](README.md) · [System specification](../README.md)

Owns Hub-side candidate matching, socket corroboration, three-tick streaks, competing-endpoint detection, same-slot peer revision, eligibility keys, and the `membership` snapshot schema in `src/membership/matcher.blood` and `src/membership/decisions.blood`. Read this when changing how peer observations become `Membership` rows or eligible service identities.

## Types and inputs

`src/membership/matcher.blood` defines `Membership`, `MatchService`, `MatchSource`, and `Candidate`, and consumes `Observation`, `ServiceEvidence`, and `PeerEvidence` admitted through [shared wire contracts](../registration/contracts.md) from [local peer diagnostics](../discovery/peers.md). `src/membership/decisions.blood` holds volatile `MatchSource` maps (`sources`, per-slot `pending`, and bounded per-slot `preserved`), volatile decision bounds (`decided` effective slots and bounded `retired` spans for pruned choices), and a monotonic `admitted` counter in `MembershipState`, reconciles promoted pending slots on `history_advanced` (`sync_membership`), attaches `membership` on `derive_history` (`admit_membership`), projects current rows on `project_history` (`project_membership`), and exports eligible keys on `history_eligible` (`eligible_membership`). All digests (`match_digest`) are lowercase 64-character hexadecimal SHA-256 hashes.

## Source admission and streak tracking

1. When an observation is admitted for agent `id` at `receipt_ms`, `admit_membership` computes its monotonic display slot via `anchor_time(contact(id), sample.generation, sample.tick, receipt_ms) / 1000` ([Observation window](../history/window.md)) and calls `promote_membership(mut state, receipt_ms / 1000)` to promote due pending sources in ascending slot order, reconcile each promoted slot via `history_revise`, and evict expired state.
2. `admit_membership` retrieves `previous` via `latest_source(state, id)`, selecting the highest-`admitted` entry for `id` across `state.sources`, `state.pending`, and `state.preserved`, increments `state.admitted`, assigns `incoming.admitted`, and removes any stale entry for `"${id}|${slot}"` from `state.pending` and `state.preserved`.
3. `match_source` filters `sample.services` to entries where `service.available == true`, extracts the primary model name `service.names[0]` (`""` when `names` is empty), collapses duplicate `${endpoint}|${generation}|${model}` entries into distinct `MatchService` structs sorted by `endpoint`, sorts `sample.addresses`, and sorts `sample.peers` by their JSON encoding. It hashes those three JSON strings into `MatchSource.evidence`.
4. `match_source` starts with `streak = 1` and `revision = match_digest("${id}|${sample.generation}|${sample.sequence}")`. When `previous` exists and satisfies all five continuity checks — `prior.session == sample.generation`, `prior.evidence == evidence`, `prior.sequence + 1 == sample.sequence`, `prior.tick + 1 == sample.tick`, and `receipt < prior.receipt + 3000` (`match_fresh`) — `streak` advances to `min(prior.streak + 1, 3)` and `prior.revision` is retained. Changes to secondary aliases (`names[1..]`) leave `evidence` and `streak` intact; a new agent session resets `streak` to `1`.
5. If `slot > receipt_ms / 1000`, `admit_membership` holds the source in `state.pending` keyed by `"${id}|${slot}"` so future-anchored points stay hidden and cannot prune live saved choices until their slot without overwriting earlier-slot pending entries; otherwise it writes to `state.sources[id]` and archives any displaced earlier-slot `live` source (`live.slot < slot && slot > floor`, where `floor = max(0, now - 1)`) into `state.preserved` keyed by `"${live.id}|${live.slot}"`. On every `advance_history` run (`sync_membership` via `history_advanced`), one-second `tick_features` call (`expire_membership`), review/snapshot evaluation (`current_matches`, `decide_match`), and subsequent admission (`admit_membership`), `promote_membership` advances each due pending slot (`source.slot <= slot`) in ascending order via `advance_membership` (updating `state.sources` only when no higher-`admitted` live source exists for `source.id`, archiving displaced or superseded entries into `state.preserved`, and calling `prune_choices` whenever a `due_slot` updates `state.sources`), reconciles `$.membership` on every point at `due_slot` via `reconcile_slot` (`history_revise`), evicts expired `sources` (`source.slot < oldest_slot(slot)`), unreachable `preserved` entries, and expired `retired` spans (`entry.until <= floor`), and persists any changed or dirty state via `save_membership`.
6. To derive the admitted point's `membership` field, `admit_membership` clones `state` into `visible` (advancing `visible` to `slot` when `slot > now` without mutating live `state`), evaluates `match_candidates(membership_sources(visible), receipt_ms)`, prunes live `state.choices` via `prune_choices` only when `slot <= now` (pruning only the cloned `visible` state when `slot > now` so live `state.choices` and `/data/hub.db` stay intact until `slot` arrives; [Review and apply a worker match](review.md)), builds per-slot sources via `slot_sources(visible, slot)` (selecting each agent's exact-`slot` source if present, or else its highest-`admitted` source strictly before `slot`, excluding sources from later slots `> slot`), evaluates `match_candidates` at `min(receipt_ms, slot * 1000 + 999)` when overridden or targeting a past slot, shrinks any `state.retired` span whose choice fails `retain_choice` against that slot's own evidence (when `slot <= now`), saves live `state`, and overlays choices effective and valid at `slot` via `apply_choices(choices_at(choice_state, slot, source_map(sources), candidates, eval_ms), ...)`.
7. For every other peer `source` in `slot_sources` with exact `source.slot == slot` (`source.id != id && source.slot == slot`), `admit_membership` calls `history_revise(source.id, slot, "membership", membership_at(source.id, candidates))`, revising `$.membership` on any existing or pending point that peer holds at exact `slot` using only evidence and decisions active at `slot` (even when a peer's live `sources` entry moved to a later slot or an earlier re-anchored slot, while leaving live `sources` and earlier slots untouched). It then appends `,"membership":<membership_at(id, candidates)>` to the admitted point.

## Corroboration, status precedence, and competition

1. `match_owners(sources, ms)` builds a map from each address in every fresh source's reported `Observation.addresses` (`ms < source.receipt + 3000`) to `source.id`. When two or more distinct fresh sources report the same address, `match_owners` overwrites that address's owner with `""` so duplicate owners cannot verify a link. Expired sources (`ms >= source.receipt + 3000`) hold no address ownership.
2. `match_candidates(sources, ms)` calls `head_candidates` for every `head` in `sources` where `!head.services.is_empty()` and `match_fresh(head, ms)` (`ms < head.receipt + 3000`).
3. For each other source `worker` (`worker.id != head.id`) within the `10000 ms` stale-worker window (`ms < worker.receipt + 10000`), `head_candidates` invokes `match_link(head, worker, owners)`:
   - For every socket in `worker.peers` with `socket.worker == true`, if `head.addresses` contains `socket.remote_ip`, `match_link` sets `signal = true`, requires `owners[socket.local_ip] == worker.id` and `owners[socket.remote_ip] == head.id` (clearing `verified` otherwise), and appends `"${local_ip}|${local_port}|${remote_ip}|${remote_port}"` to `outgoing`. If `head.addresses` omits `socket.remote_ip`, `match_link` still sets `signal = true` if any `head.peers` entry matches the reversed IP pair and `worker.addresses` contains `socket.local_ip`.
   - If `signal` remains `false`, `match_link` returns `.None`.
   - For every socket in `head.peers` whose `remote_ip` is in `worker.addresses`, `match_link` clears `verified` if `head.addresses` lacks `local_ip` and appends the reversed tuple `"${remote_ip}|${remote_port}|${local_ip}|${local_port}"` to `incoming`.
   - If both `incoming` and `outgoing` are empty, `match_link` returns `.None`; otherwise it sorts both vectors and returns `.Some(verified && incoming == outgoing)`.
4. When `match_link` returns `.Some(reversed)` for a worker failing `match_fresh(worker, ms)` (`3000 <= ms - worker.receipt < 10000`), `head_candidates` sets `stale = true` and omits that worker from `workers`, `evidence`, and `revisions`. For a fresh linked worker, it appends `worker.id` to `workers`, `"${worker.id}|${worker.evidence}"` to `evidence`, and `worker.revision` to `revisions`, clearing `reciprocal` when `!reversed` and clearing `ready` when `worker.streak < 3` (`ready` starts as `head.streak == 3`).
5. `head_candidates` sorts `workers`, `evidence`, and `revisions`, hashes `join(revisions, "")` into the base `revision` and `"${reciprocal}|${join(evidence, "")}"` into `Candidate.evidence`, and emits one `Candidate` per distinct `service.endpoint` on `head`:
   - `Membership.id` is `match_digest("${head.id}|${service.endpoint}")`.
   - `Candidate.identity` is `match_digest("${id}|${service.generation}|${service.model}")`.
   - Before competition and saved choices, `status` and `basis` follow this exact precedence:
     1. Multiple `MatchService` entries share `service.endpoint` (`repeated > 1`): `status = "unresolved"`, `basis = "duplicate"`.
     2. `stale` is `true`: `status = "unresolved"`, `basis = "stale"`.
     3. `workers` is empty: `status = "independent"`, `basis = "separate"`.
     4. `reciprocal` is `false`: `status = "unresolved"`, `basis = "partial"`.
     5. `ready` is `false`: `status = "unresolved"`, `basis = "collecting"`.
     6. Otherwise: `status = "inferred"`, `basis = "reciprocal"`.
   - `eligible` is `status != "unresolved"`, and `reviewable` is `!stale && repeated == 1 && !workers.is_empty()`.
6. When two or more candidates exist across all fresh heads, `match_candidates` checks every pair with `overlapping_matches(a, b)`, which returns `true` when `a.id != b.id` and either candidate lists the other's `head` in `workers` or both share any worker ID (catching both competing heads and multiple endpoints on the same head sharing workers). For each candidate with conflicts, `match_candidates` sorts conflicting `"${other.identity}|${other.evidence}"` strings, hashes them into `candidate.evidence`, and sets `status = "unresolved"`, `basis = "competing"`, and `eligible = false`.
7. `apply_choices` overlays persisted choices, clears `reviewable` whenever `status != "unresolved"`, and hashes `"${row.revision}|${candidate.identity}|${candidate.evidence}|${row.status}|${row.reviewable}"` into the final opaque `Membership.revision` ([Review and apply a worker match](review.md)).

## Eligibility and snapshot schema

- **Eligibility (`eligible_membership`):** The `history_eligible` hook appends `"@membership"` as the first element of `ids`, followed by `"${row.head}|${row.endpoint}|${row.generation}"` for every candidate in `current_matches(ms)` where `row.eligible == true` (`independent`, `inferred`, `confirmed`, and `dismissed`). [Inference](../inference/performance.md) checks `ids[0] == "@membership"` so an active membership provider with zero eligible services produces a totals object with `tokens_per_second: null`, `waiting: null`, and `partial: true` (unknown readings distinct from measured zero) rather than `totals: null`.
- **Top-level vs per-point `membership`:** `project_membership` emits all rows from `current_matches(ms)` in the top-level `membership` array on `GET /api/v1/snapshot`. `membership_at` filters each plotted point's `membership` array to rows where `row.head == agent_id || row.workers.contains(agent_id)`.
- **`Membership` JSON fields:**

| Field | Type | Meaning |
|---|---|---|
| `id` | `str` | `sha256("${head}\|${endpoint}")` (64 lowercase hex) |
| `revision` | `str` | Opaque 64 lowercase hex hash of base revision, `identity`, `evidence`, `status`, and `reviewable` |
| `head` | `str` | Serving Spark agent ID (64 lowercase hex) |
| `endpoint` | `str` | Serving endpoint address and port |
| `generation` | `str` | Service run generation string |
| `model` | `str` | Primary model name (`ServiceEvidence.names[0]`, or `""` when absent) |
| `workers` | `Vec<str>` | Sorted fresh linked worker agent IDs |
| `status` | `str` | One of `independent`, `unresolved`, `inferred`, `confirmed`, `dismissed` |
| `basis` | `str` | One of `partial`, `competing`, `stale`, `collecting`, `reciprocal`, `duplicate`, `separate` |
| `eligible` | `bool` | `true` for `independent`, `inferred`, `confirmed`, `dismissed`; `false` for `unresolved` |
| `reviewable` | `bool` | `true` only when `status` is `unresolved`, `workers` is non-empty, no linked worker is stale, no duplicate conflicting service shares `endpoint`, and `apply_choices` has not downgraded a retained choice to `stale` |

## Limits

- Freshness window (`match_fresh`): strictly `< 3,000 ms` (`ms < source.receipt + 3000`).
- Stale-worker window: strictly `< 10,000 ms` (`ms < worker.receipt + 10000`); linked workers aged `3,000–9,999 ms` produce `basis: "stale"` and `reviewable: false`, and workers aged `>= 10,000 ms` are ignored.
- Streak threshold and cap: `3` consecutive source ticks (`sequence + 1`, `tick + 1`, identical session `generation`, identical `evidence` digest, `< 3,000 ms` between receipts).
- Volatile source retention: `900` seconds (`[now - 899, now]`) in `state.sources`; `state.pending` holds future-anchored sources (`slot > receipt_ms / 1000`) keyed by `"${id}|${slot}"` until `advance_membership` reaches their slot; `state.preserved` retains promoted superseded slot sources and displaced prior sources needed for revisable slots `>= max(0, now - 1)` keyed by `"${id}|${slot}"`; `state.retired` retains pruned choice bounds while `entry.until > max(0, now - 1)`.
- Unavailable services (`available == false`) produce no `MatchService` and no `Membership` row.
- Per-observation admission caps are owned by [Observation reporting and admission](../registration/reporting.md#validate-and-admit-observations-on-the-hub).
- Same-slot peer revision (`history_revise`) updates only `$.membership` for peers at the identical `slot` and never alters earlier slots.

## Decisions

- [Require corroboration before grouping workers](../../adr/0006-membership-evidence.md)
- [Persist match choices in Hub storage with revision checks and provider sentinel](../../adr/0800-durable-match-choices-and-revision-concurrency.md)
