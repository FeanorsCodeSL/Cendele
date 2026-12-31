# Worker corroboration and matching
[Membership](README.md) · [System specification](../README.md)

Owns Hub-side candidate matching, attribution of worker connections to services, socket corroboration, three-tick streaks, competing-endpoint detection, same-slot peer revision, eligibility keys, and the `membership` snapshot schema in `src/membership/matcher.blood` and `src/membership/decisions.blood`. Read this when changing how peer observations become `Membership` rows or eligible service identities.

## Types and inputs

`src/membership/matcher.blood` defines `Membership`, `MatchService`, `MatchReading`, `MatchSource`, `MatchLink`, `MatchClaim`, and `Candidate`, and consumes `Observation`, `ServiceEvidence`, and `PeerEvidence` admitted through [shared wire contracts](../registration/contracts.md) from [local peer diagnostics](../discovery/peers.md). `src/membership/decisions.blood` holds volatile `MatchSource` maps (`sources`, per-slot `pending`, and bounded per-slot `preserved`), volatile decision bounds (`decided` effective slots and bounded `retired` spans for pruned choices), and a monotonic `admitted` counter in `MembershipState`, reconciles promoted pending slots on `history_advanced` (`sync_membership`), attaches `membership` on `derive_history` (`admit_membership`), projects current rows on `project_history` (`project_membership`), and exports eligible keys on `history_eligible` (`eligible_membership`). All digests (`match_digest`) are lowercase 64-character hexadecimal SHA-256 hashes.

## Source admission and streak tracking

1. `transition_membership(mut state, ms, report)` advances the live state to `now = ms / 1000` and then admits the optional `MembershipReport`. [History](../history/window.md#admission-and-receipt-time-anchoring) supplies both receipt time and the assigned slot through `derive_history`. Time-only advances via `history_advanced` and reviews via `decide_match` use the same transition with `.None`. The transition has no Hub effects. It returns `MembershipChanges` with the admitted point's rows, ordered `MembershipRevision` values and a flag for volatile state changes.
2. `record_membership` retrieves `previous` via `latest_source(state, id)`, selecting the highest-`admitted` entry for `id` across `state.sources`, `state.pending`, and `state.preserved`, increments `state.admitted`, assigns `incoming.admitted`, and removes any stale entry for `"${id}|${slot}"` from `state.pending` and `state.preserved`.
3. `match_reading_of` turns a report into one `MatchReading`. It keeps services with `available == true` and the primary model name `service.names[0]` (`""` when `names` is empty), collapses entries that agree on endpoint, generation, model, engine and coordination port, and sorts them by `endpoint`. `worker_engine` maps `nim-vllm` to `vllm`, `nim-sglang` to `sglang` and an absent `kind` to `vllm`. `claimed` holds every coordination port that a vLLM, SGLang or TensorFold service of the report declares, including unavailable services. `evidence` hashes services, claimed ports, sorted `addresses` and sorted `peers`.
4. `MatchSource.readings` lists the newest reading first, followed by the earlier readings needed to cover three reports. Equal consecutive reports share one entry and raise its `streak` up to `3`. `match_source` continues from `previous` only when `prior.session == sample.generation`, `prior.sequence + 1 == sample.sequence`, `prior.tick + 1 == sample.tick`, and `receipt < prior.receipt + 3000` (`match_fresh`). It then retains `prior.revision` even when the content changes. Otherwise it starts one reading with `streak = 1` and `revision = match_digest("${id}|${sample.generation}|${sample.sequence}")`. Changes to secondary aliases (`names[1..]`) leave the reading unchanged.
5. For `slot <= now`, `record_membership` replaces `state.sources[id]`. When `slot == now` it preserves a displaced earlier-slot source in `state.preserved` for late reconciliation. For `slot > now` it holds the report in `state.pending` and advances a private projection to the assigned second. Only the projection can prune choices or promote sources ahead of the live clock. Projected advances emit no promotion revisions.
6. `reconcile_admission` evaluates live candidates and [prunes choices](review.md#choice-matching-retention-and-overlay) at receipt time. It evaluates point candidates against `slot_sources` at `min(receipt_ms, slot * 1000 + 999)`. It reuses the live candidates only when the evidence and evaluation times agree. A live admission also shortens retired decision spans invalidated by that slot's evidence.
7. `capture_slot` records the new point's rows and a revision for every other source at that exact slot. This includes peers held for a future second. A fallback from an earlier slot contributes evidence without receiving a revision.

## Promotion and revision order

1. `advance_membership` collects due pending sources once, ordered by `(slot, admitted)`. For each second it promotes all reports before evaluating any choice. A higher admission sequence already live for the same agent keeps precedence. Displaced earlier sources and superseded held sources stay in `state.preserved`.
2. If a promotion changed live sources, prune choices at the later of slot start and the latest receipt among those promoted to live. Evict unreachable evidence for this second. `reconcile_promotion` evaluates its points at the later of slot start and the latest receipt among all exact-slot sources, including preserved ones.
3. `slot_sources` chooses each agent's exact-slot source, otherwise the highest admission sequence strictly before the slot. Both promotion and admission overlay only [choices effective at that slot](review.md#choice-matching-retention-and-overlay). Promotion captures rows for every exact-slot source before the next second or final clock jump can evict evidence.
4. `save_membership` applies captured revisions in order with [`history_revise`](../history/window.md#shared-hub-reads-and-membership-revision), retries dirty choice writes and caches changed state. Snapshot projection and eligibility read this advanced state without advancing time again.

## Attribution to one deployment

A deployment is one service, the connections it can own and the workers behind them. `match_link(head, worker, .Some(service))` collects those connections from both readings.

- `takes_workers` admits `vllm`, `sglang` and `tensorfold`. Services of any other kind are always `independent`.
- `worker_socket` accepts a socket of the worker Spark when `worker == true`, `worker_engine(socket.kind)` equals the engine of the service and `owns_connection` holds. A worker socket without `kind` counts as vLLM.
- `head_socket` accepts a socket of the Serving Spark when `owns_connection` holds and its engine does not differ. The matching worker sockets decide the engine: one of them must name it. A connection reported for several engines counts once per engine. Without one, the `kind` of the head-side socket decides, and a socket without `kind` is accepted.
- `owns_connection(service, near, far, near_port, far_port)` takes the ports from the side of the service. A service with `coordination` owns only connections where `near_port` equals it. A service without `coordination` owns a connection unless its own Spark declares `near_port`, the other Spark declares `far_port`, or `near_port >= 32768` while `far_port < 32768`, which shows that the other Spark listens.

| Reports | Result |
|---|---|
| Serving Spark without `kind` or `coordination`, worker without `kind` | Matched as vLLM on any port |
| Serving Spark with `kind: vllm` or `nim-vllm`, worker without `kind` | Matched, on the declared port when there is one |
| Serving Spark without `kind`, worker with `kind: vllm` | Matched |
| Serving Spark with another engine, worker without `kind` | Not matched |

## Corroboration, status precedence, and competition

1. `match_owners(sources, ms)` builds a map from each address in every fresh source's reported `Observation.addresses` (`ms < source.receipt + 3000`) to `source.id`. When two or more distinct fresh sources report the same address, `match_owners` overwrites that address's owner with `""` so duplicate owners cannot verify a link. Expired sources (`ms >= source.receipt + 3000`) hold no address ownership.
2. `match_candidates(sources, ms)` calls `head_candidates` for every fresh `head` with available services, which emits one `Candidate` per distinct `service.endpoint` through `deployment_candidate`.
3. For each other source `worker` within the `10000 ms` stale-worker window (`ms < worker.receipt + 10000`), `match_link` keeps only connections attributed to the service:
   - `outgoing` holds `"${worker_ip}|${worker_port}|${head_ip}|${head_port}"` for each worker socket whose `remote_ip` is in `head.addresses`, and sets `signal`. When `head.addresses` omits that address, `signal` is set only if a `head.peers` entry has the reversed IP pair and `worker.addresses` contains `socket.local_ip`.
   - `incoming` holds the same tuple form for each head socket whose `remote_ip` is in `worker.addresses`.
   - The Sparks are `linked` when `signal` is set and at least one list is not empty. `verified_link` requires equal lists, every worker address owned by the worker and every head address owned by the head.
4. A linked worker failing `match_fresh` (`3000 <= ms - worker.receipt < 10000`) sets `stale` and is omitted from `workers`, `evidence` and `revisions`. A fresh one is added with its `link_text`. `reciprocal` stays `true` only while every link is verified.
5. The streak counts, from the newest reading backward, the consecutive readings that give the same view of this deployment:
   - `worker_streak` compares the `link_text` of each worker reading against the current head reading.
   - `head_streak` compares `head_view`: the runs reported on the endpoint, the other services on the Spark with the same engine and coordination port, and the `link_text` toward each source in the stale-worker window.
   - Other services, addresses, sockets and claimed ports do not enter either view. A connection, participant or possible owner that appears or disappears restarts the count, and so does a new session or a skipped report.
6. Identity and evidence of a candidate:
   - `Membership.id` is `match_digest("${head.id}|${service.endpoint}")`.
   - `Candidate.identity` is `match_digest("${id}|${service.generation}|${service.model}")`.
   - `Candidate.evidence` is `match_digest("${reciprocal}|${links}")`, where `links` joins the sorted `"${worker.id}|${link_text}"` values.
   - The base `revision` hashes the sorted `MatchSource.revision` values of the head and its fresh workers.
   - Before competition and saved choices, `status` and `basis` follow this exact precedence:
     1. Multiple `MatchService` entries share `service.endpoint` (`repeated > 1`): `status = "unresolved"`, `basis = "duplicate"`.
     2. `stale` is `true`: `status = "unresolved"`, `basis = "stale"`.
     3. `workers` is empty: `status = "independent"`, `basis = "separate"`.
     4. `reciprocal` is `false`: `status = "unresolved"`, `basis = "partial"`.
     5. The head or a worker has a streak below `3`: `status = "unresolved"`, `basis = "collecting"`.
     6. Otherwise: `status = "inferred"`, `basis = "reciprocal"`.
   - `eligible` is `status != "unresolved"`, and `reviewable` is `!stale && repeated == 1 && !workers.is_empty()`.
7. `contested_by(claim, rival)` compares two candidates that both have workers and the same engine:
   - On one Serving Spark they contest each other when their `coordination` values are equal, including both absent, because both could own the same connections.
   - On different Serving Sparks, a claim without `coordination` is contested when the two groups share any Spark. A claim with `coordination` is not, so a declared group keeps its state while the undeclared one stays unresolved.
   - For each contested candidate, `match_candidates` sorts the `"${other.identity}|${other.evidence}"` strings of its rivals, hashes them into `candidate.evidence`, and sets `status = "unresolved"`, `basis = "competing"`, and `eligible = false`.
8. `apply_choices` overlays persisted choices, clears `reviewable` whenever `status != "unresolved"`, and hashes `"${row.revision}|${candidate.identity}|${candidate.evidence}|${row.status}|${row.reviewable}"` into the final opaque `Membership.revision` ([Review and apply a worker match](review.md)).

## Eligibility and snapshot schema

- **Eligibility (`eligible_membership`):** The `history_eligible` hook appends `"@membership"` as the first element of `ids`, followed by `"${row.head}|${row.endpoint}|${row.generation}"` for every candidate in `current_matches(state, ms)` where `row.eligible == true` (`independent`, `inferred`, `confirmed`, and `dismissed`). [Inference](../inference/performance.md) checks `ids[0] == "@membership"` so an active membership provider with zero eligible services produces a totals object with `tokens_per_second: null`, `waiting: null`, and `partial: true` (unknown readings distinct from measured zero) rather than `totals: null`.
- **Top-level vs per-point `membership`:** `project_membership` emits all rows from `current_matches(state, ms)` in the top-level `membership` array on `GET /api/v1/snapshot`. `membership_at` filters each plotted point's `membership` array to rows where `row.head == agent_id || row.workers.contains(agent_id)`.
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
- Streak threshold and cap: `3` consecutive source ticks (`sequence + 1`, `tick + 1`, identical session `generation`, identical view of the deployment, `< 3,000 ms` between receipts).
- Listening-port boundary for a service without `coordination`: `32768`, the first ephemeral port of the Linux default range.
- Volatile source retention: `900` seconds (`[now - 899, now]`) in `state.sources`; `state.pending` holds future-anchored sources (`slot > receipt_ms / 1000`) keyed by `"${id}|${slot}"` until `advance_membership` reaches their slot; `state.preserved` retains promoted superseded slot sources and displaced prior sources needed for revisable slots `>= max(0, now - 1)` keyed by `"${id}|${slot}"`; `state.retired` retains pruned choice bounds while `entry.until > max(0, now - 1)`.
- Unavailable services (`available == false`) produce no `MatchService` and no `Membership` row. Their declared coordination port stays claimed.
- Per-observation admission caps are owned by [Observation reporting and admission](../registration/reporting.md#validate-and-admit-observations-on-the-hub).
- Same-slot peer revision (`history_revise`) updates only `$.membership` for peers at the identical `slot` and never alters earlier slots.

## Decisions

- [Require corroboration before grouping workers](../../adr/0006-membership-evidence.md)
- [Persist match choices in Hub storage with revision checks and provider sentinel](../../adr/0800-durable-match-choices-and-revision-concurrency.md)
- [Attribute workers to one deployment by engine and port](../../adr/0016-group-attribution.md)
