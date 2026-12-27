# Overview coverage map

Every passage from the prior Overview documentation mapped to its destination or reason for removal.

## `docs/specification/overview/README.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| `What it owns` ("The overview and Spark detail timeline, selection links, live and disconnected state, and accessible navigation across devices.") | `moved` and `linked` | Narrowed to Overview's timeline, `?at=BOOT.SLOT` propagation, controls, layout, and loss presentation in `docs/specification/overview/README.md#what-it-owns`; browser connection tracking and Spark contact/sensor freshness linked to `docs/specification/registration/contracts.md`, `docs/specification/history/freshness.md`, and `docs/specification/history/snapshot.md`. |
| `How it behaves` (select moment, open Spark, return keeps moment until expiry, live contact warnings stay visible) | `moved` | Rewritten as bulleted present-tense rules linked to `docs/specification/overview/timeline.md` sections in `docs/specification/overview/README.md#how-it-behaves`. |
| `Where to change it` (prose naming `page.blood`, `details.blood`, `assets/timeline.js`, `assets/overview.css`) | `moved` | Replaced with `Change \| Start in` table in `docs/specification/overview/README.md#where-to-change-it`, adding `src/overview/feature.json` and `src/overview/package.blood`. |
| `Source and verification` (inline links to `package.blood`, `stories/timeline.md`, `verify.md`) | `moved` | Replaced with `Behavior \| Implementation \| Tests` table in `docs/specification/overview/README.md#source-and-verification` naming all six `src/overview/**` files and `tests/{cases,live}/VIEW-01.py`, keeping links to `stories/timeline.md` and `docs/agents/verify.md`. |
| `Outcomes to preserve` (prose on gaps, no nearby substitution, unresolved exclusion, expiry/disconnect text) | `moved` | Replaced with `Outcome \| How to check it \| Proving test` table in `docs/specification/overview/README.md#outcomes-to-preserve` naming exact proving tests in `tests/cases/VIEW-01.py` and `tests/live/VIEW-01.py`. |
| `Surface` row `/` | `linked` | Linked to route owner `docs/specification/access/README.md#surface`; Overview interactive controls documented in `docs/specification/overview/README.md#surface`. |
| `Surface` row `/sparks/{agentId}` | `linked` | Linked to route owner `docs/specification/registration/README.md#surface`. |
| `Surface` row `?at=BOOT.TICK` | `moved` | Moved into 4-column `Surface` table in `docs/specification/overview/README.md#surface` and corrected to `?at=BOOT.SLOT` (Hub observation slot). |
| `Architectural decisions` (`0008-shared-selection.md`) | `moved` | Retained in `docs/specification/overview/README.md#architectural-decisions` alongside new ADR `0900-representative-engine-and-busiest-port.md`. |
| `Topics` item `[Compare a selected second](timeline.md)` | `moved` | Retained in `docs/specification/overview/README.md#topics` with a one-line scope summary. |
| `Topics` item `[Product contract](stories/timeline.md)` | `dropped` | Removed from `## Topics` per linked knowledge base standard (`stories/*.md` are product contracts indexed in `docs/specification/stories.md`, not topics). |

## `docs/specification/overview/timeline.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| Opening line linking ADR `0008` and `../history/window.md` | `moved` | Replaced with scope-first opening sentence, linked `../history/window.md` in `## Select and compare a second`, and linked ADRs `0008` and `0900` under `## Decisions` in `docs/specification/overview/timeline.md`. |
| `Follow a slowdown` step 1 (compare generation/latency, link `inference/performance.md` and `membership/review.md`) | `moved` and `linked` | Moved into `docs/specification/overview/timeline.md#cluster-indicators-traces-and-card-summaries`, linking `../inference/performance.md` and `../membership/review.md`. |
| `Follow a slowdown` step 2 (slider pointer/touch/arrows, `?at=BOOT.TICK`, exact slot, match agent/endpoint/generation, no line join across gap or identity change) | `moved` | Moved into `docs/specification/overview/timeline.md#select-and-compare-a-second` and `#cluster-indicators-traces-and-card-summaries`, corrected to `?at=BOOT.SLOT`, adding `item.eligible`, exact `rateIdentity`/`latencyIdentity`/`generation` keys, and `#earlier`/`#later`/`End` behavior. |
| `Follow a slowdown` step 3 (follow Spark link, link `hardware/readings.md`, keep Hub time label, **Back to live**, expand **Memory history & network**) | `moved` and `linked` | Moved into `docs/specification/overview/timeline.md#page-composition-and-visibility`, `#select-and-compare-a-second`, and `#cluster-indicators-traces-and-card-summaries`; full sensor/port formatting linked to `../hardware/network.md` instead of duplicating `hardware/readings.md`. |
| `Respond to losses` ("Update `window.cendele.connected` before dispatching `cendele:disconnected`", "Display the last update on browser disconnection", "On recovery request a new snapshot") | `linked` | Owned by `src/registration/assets/snapshot.js`; linked to `docs/specification/registration/contracts.md` and `docs/specification/history/snapshot.md` from `docs/specification/overview/timeline.md#respond-to-losses`. |
| `Respond to losses` (live contact warnings independent of historical selection, Hub boot/window expiry notice and return to live) | `moved` | Moved into numbered `docs/specification/overview/timeline.md#respond-to-losses` covering `restoreSelection()`, `cendele:selection` expiry notice, and `cendele:disconnected` handler; corrected `"selected tick"` to Hub observation slot and linked `../history/freshness.md`. |

## `docs/specification/overview/stories/timeline.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| Legacy `[Capability](../README.md)` breadcrumb | `moved` | Updated to standard `[Overview](../README.md) · [User stories](../../stories.md)` breadcrumb in `docs/specification/overview/stories/timeline.md`. |
| `VIEW-01` story sentence and three informal bullet criteria | `moved` | Rewritten with `**Story.**` prefix and eight plain-language `- **AC1:**`–`- **AC8:**` Given/when/then criteria matching every behavior proved by `tests/cases/VIEW-01.py` and `tests/live/VIEW-01.py`. |
| Legacy `Story \| Automated \| Live` file-link table | `moved` | Replaced with `Story \| Criterion \| Test` table in `docs/specification/overview/stories/timeline.md#test-contract` naming exact proving test methods. |

## `docs/adr/0008-shared-selection.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| Single body paragraph on `?at=` shared selection and no adjacent substitution | `moved` | Refined in place in `docs/adr/0008-shared-selection.md` (single paragraph, explicitly naming `?at=BOOT.SLOT`). |
| `Governs` line omitting `src/overview/details.blood` with duplicate `and` | `moved` | Updated in place in `docs/adr/0008-shared-selection.md` to include `src/overview/details.blood` and remove the duplicate `and`. |
