# Fragment 08: Membership legacy documentation coverage map

Maps every passage from prior `membership` documentation to its destination (`moved`, `linked`, or `dropped`).

## Prior `docs/specification/membership/README.md`

| Prior passage | Disposition | Target or reason |
|---|---|---|
| `# Membership` and `[System specification](../README.md)` | moved | `docs/specification/membership/README.md` (added scope line with glossary link and `Architectural decisions` pointer) |
| `## What it owns` | moved | `docs/specification/membership/README.md#what-it-owns` (expanded to name all owned Hub behavior and `/data/hub.db` persistence) |
| `## How it behaves` | moved | `docs/specification/membership/README.md#how-it-behaves` (linked each rule to `matching.md`/`review.md` and added accurate `reviewable: true` vs `reviewable: false` conditions) |
| `## Where to change it` (prose naming 3 files) | moved | `docs/specification/membership/README.md#where-to-change-it` (`Change \| Start in` table covering all 9 files under `src/membership/`) |
| `## Source and verification` (3 inline links) | moved | `docs/specification/membership/README.md#source-and-verification` (`Behavior \| Implementation \| Tests` table plus links to `stories/review.md` and `docs/agents/verify.md`) |
| `## Outcomes to preserve` (prose without tests) | moved | `docs/specification/membership/README.md#outcomes-to-preserve` (`Outcome \| How to check it \| Proving test` table citing exact tests in `matcher_tests.blood`, `GROUP-01.py`, `live/GROUP-01.py`, `VIEW-01.py`, `RATE-01.py`) |
| `## Surface`: `/matches`, `POST /api/v1/matches/{id}/confirm`, `POST /api/v1/matches/{id}/dismiss` | moved | `docs/specification/membership/README.md#surface` (4-column `Entry point \| Authorization \| Side effects \| Response` table with explicit `GET /matches`) |
| `## Surface`: `GET /api/v1/snapshot` returning "group identity and coverage" | linked / dropped | Route linked to `docs/specification/registration/README.md#surface` (single-home surface ownership); bogus `coverage` claim dropped because `src/membership/**` emits no `coverage` field |
| `## Architectural decisions`: `0006` | moved | `docs/specification/membership/README.md#architectural-decisions` (kept `0006` and added `0800`) |
| `## Topics`: `matching.md`, `review.md` | moved | `docs/specification/membership/README.md#topics` (with one-line summaries) |
| `## Topics`: `[Product contract](stories/review.md)` | dropped | Removed from `## Topics` per standard (`stories/*.md` is not a topic); linked from `## Source and verification` and indexed in `docs/specification/stories.md` |

## Prior `docs/specification/membership/review.md`

| Prior passage | Disposition | Target or reason |
|---|---|---|
| Opening link to ADR `0006` and `discovery/models.md` | moved | Split into scope and `## Decisions` sections of `matching.md` and `review.md` (linking `discovery/peers.md`, `registration/contracts.md`, `history/window.md`, `inference/performance.md`, `access/sessions.md`) |
| `## Evaluate a candidate` (steps 1–3) | moved | `docs/specification/membership/matching.md` (corrected `"registered interface addresses"` to reported `Observation.addresses` unique fresh ownership; added exact structs/functions, streak continuity, competing endpoints, same-slot `history_revise`, and `state.pending`) |
| `## Review evidence` (steps 1–3) | moved | `docs/specification/membership/review.md` (expanded with overview `#membership` panel, `/matches` UI behavior, and `matching_choice`/`retain_choice`/`apply_choices` rules including stale downgrade) |
| `## Snapshot and actions`: `membership` array schema, states, `basis`, and `history_eligible` `@membership` sentinel | moved | `docs/specification/membership/matching.md` (added top-level vs per-point filtering, distinct `id`/`identity`/eligibility keys, and exact `basis` wire strings) |
| `## Snapshot and actions`: reviewable gating and `POST /api/v1/matches/{id}/{confirm,dismiss}` validation and `400`/`409` rules | moved | `docs/specification/membership/review.md` (consolidated duplicate `409` statements and added `401`, `403`, `404`, `503`, `8192`-byte form cap, and `256`-byte revision cap) |
| `## Keep decisions separate from observations` | moved | `docs/specification/membership/review.md` (added exact `/data/hub.db` `user_version` 1→2 migration, `1 MiB` / `256` / `1..31` / 64-hex startup validation, and volatile C heap cache) and rationale recorded in `docs/adr/0800-durable-match-choices-and-revision-concurrency.md` |

## Prior `docs/specification/membership/stories/review.md`

| Prior passage | Disposition | Target or reason |
|---|---|---|
| Breadcrumb `[Capability](../README.md)` | moved | Replaced with `[Membership](../README.md) · [User stories](../../stories.md)` and scope line in `docs/specification/membership/stories/review.md` |
| `#### GROUP-01` story sentence | moved | Retained ID `GROUP-01` with `**Story.**` prefix in `docs/specification/membership/stories/review.md` |
| Bullet 1 ("A head and its workers appear together after three matching observations...") | moved | Rewritten as `AC1` (using `"Serving Spark"` instead of internal `"head"`), plus `AC2` (cross-citing `VIEW-01` and `RATE-01` for counting once in totals) and `AC3` (competing Serving Spark revocation preserving earlier slots) |
| Bullet 2 ("If the evidence is incomplete, I can see what is uncertain, confirm a match or keep the machines separate.") | moved / dropped | Proved separate cards, controls, live confirmation, and API dismissal moved to `AC4`; unproved rendered uncertainty basis text and live browser dismissal dropped from contract and logged in `08-findings.md` |
| Bullet 3 ("My decision survives a restart after fresh evidence agrees. If the deployment changes while I review it, I see the revised evidence before deciding again.") | moved / dropped | Proved confirmed restart/lapse survival moved to `AC5`, HTTP stale-revision conflict rejection moved to `AC6`, and matcher unit safeguards added as `AC7`; unproved dismissed restart survival and browser `409` UI rendering dropped from contract and logged in `08-findings.md` |
| `## Test contract` (`Story \| Automated \| Live`) | moved | Replaced with per-AC `Story \| Criterion \| Test` table in `docs/specification/membership/stories/review.md` naming exact test functions and methods |

## Prior `docs/adr/0006-membership-evidence.md`

| Prior passage | Disposition | Target or reason |
|---|---|---|
| Single paragraph referencing `"registered interfaces"` | moved | Corrected in `docs/adr/0006-membership-evidence.md` to reported interface addresses uniquely owned by fresh Sparks, and added same-slot peer revision without changing earlier slots |
| `Governs ` line | moved | Expanded in `docs/adr/0006-membership-evidence.md` to include `matching.md`, `review.md`, `review.blood`, `native/membership.c`, and `assets/membership.js` |
