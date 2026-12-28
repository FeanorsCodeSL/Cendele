# Overview
[System specification](../README.md)

Read this capability for the synchronized 15-minute overview and Spark detail timeline, URL selection propagation, interactive time controls, responsive layout, and Overview's disconnect and expiry presentation. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

Overview owns the synchronized 15-minute timeline panel on the cluster overview (`cluster_overview`) and Spark detail (`spark_timeline`) pages, `?at=BOOT.SLOT` selection propagation and restoration, interactive timeline controls and Spark card composition, responsive overview/detail navigation across phone, tablet, and desktop widths, and Overview's presentation of live, selected, expired, and disconnected states.

Browser snapshot polling, `window.cendele.connected`, `#connection-warning`, and `cendele:disconnected` emission belong to [Registration](../registration/contracts.md). Spark contact states (`awaiting`, `online`, `offline`), sensor freshness, and the 900-second window and browser history cache belong to [History](../history/freshness.md) and [Snapshot pagination and browser cache](../history/snapshot.md).

## How it behaves

- Overview and Spark detail share one 15-minute timeline panel (`#monitor`, hidden when zero Sparks exist) and carry an exact [selected second](timeline.md#select-and-compare-a-second) across navigation via `?at=BOOT.SLOT` until the administrator clicks **Back to live** or the slot leaves the retained window.
- Overview aggregates [eligible services and traces](timeline.md#cluster-indicators-traces-and-card-summaries) per Hub observation slot from `item.eligible` membership entries, displays `service.engines[0]` of the first eligible service for first-token P95 latency and KV cache, aligns each chart's selection marker to its own axis and `viewBox` (including the fixed 900-second `900×96` memory-history graph), and summarizes each Spark's single busiest network port on collapsed cards—displaying `"Offline"` and `"Awaiting data"` for live offline and awaiting Sparks (matching expanded hardware panels), `"Gap"` for live contact gaps or missing historical slots, and `"Unavailable"` when no port is reported in the current reading.
- Missing slots and trace identity changes break SVG lines without substituting nearby values, while [loss and expiry handling](timeline.md#respond-to-losses) disables time controls and reports `"Hub disconnected"` on `cendele:disconnected` (including initial-load failures before any snapshot arrives) and announces expiry in `#selection-notice` without altering independent per-Spark live contact warnings.
- [Responsive layout and breakpoints](timeline.md#responsive-layout-and-breakpoints) keep labels, charts, and long Spark names readable without horizontal scrolling down to 320 CSS pixels.

## Where to change it

| Change | Start in |
|---|---|
| Hub feature dependencies (`history`, `discovery`, `hardware`, `inference`, `membership`) and `overview_panels` / `detail_panels` hooks | `src/overview/feature.json` |
| Blood package manifest | `src/overview/package.blood` |
| Shared timeline header and controls markup, overview indicator cells, and collapsed Spark card template (`cluster_overview`) | `src/overview/page.blood` |
| Spark detail timeline markup (`spark_timeline`) and detail memory heading template | `src/overview/details.blood` |
| Card composition, `?at=BOOT.SLOT` sync and restoration, aggregation, SVG trace plotting, busiest-port summary, keyboard/pointer controls, and disconnect/expiry handlers | `src/overview/assets/timeline.js` |
| Timeline styling, disconnected visual rules, card layout, and responsive breakpoints (`950px`, `760px`, `600px`) | `src/overview/assets/overview.css` |

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Compare a selected second](timeline.md) | `src/overview/feature.json`, `src/overview/package.blood`, `src/overview/page.blood`, `src/overview/details.blood`, `src/overview/assets/timeline.js`, `src/overview/assets/overview.css` | `tests/cases/VIEW-01.py`, `tests/live/VIEW-01.py` |

See the [product contract](stories/timeline.md) for user acceptance criteria and the [verification playbook](../../agents/verify.md) for runnable Gate 1 and Gate 2 commands.

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| Exact selected second (`?at=BOOT.SLOT`) and time label survive overview → Spark detail → overview navigation via pointer, touch, and keyboard, markers align to each graph's axis and height (including `.memory-history` when `now - oldest < 899`), and **Back to live** returns to live readings | `python scripts/check.py VIEW-01` and `python scripts/live.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect`, `tests/live/VIEW-01.py::main` |
| A missing slot shows `"Gap"` without substituting a nearby value and breaks the Spark GPU trace into separate path segments, while collapsed `.port-summary` labels live `"Offline"`, `"Awaiting data"`, `"Gap"`, and `"Unavailable"` states accurately | `python scripts/check.py VIEW-01` and `python scripts/live.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect`, `tests/live/VIEW-01.py::main` |
| No horizontal page overflow occurs at 320, 390, 768, and 1,376 CSS pixels even with a 96-character Spark display name | `python scripts/check.py VIEW-01` and `python scripts/live.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/live/VIEW-01.py::main` |
| Browser disconnection (including before the first snapshot succeeds) leaves live state off and shows `"Hub disconnected"` without marking Sparks `"Offline"`, and valid selection or live view recovers on reconnection | `python scripts/check.py VIEW-01` and `python scripts/live.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_disconnected_recovery_contact_loss_and_selection_expiry`, `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect`, `tests/live/VIEW-01.py::main` |
| Live per-Spark contact warnings (`"Offline"`, `"Online"`) stay visible and update while inspecting a historical second | `python scripts/check.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_disconnected_recovery_contact_loss_and_selection_expiry` |
| Expired selections and URLs carrying another Hub boot ID announce expiry in `#selection-notice` (`role="status"`) and return to live view | `python scripts/check.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_disconnected_recovery_contact_loss_and_selection_expiry`, `tests/cases/VIEW-01.py::SharedTimeline.test_another_hub_boot_cannot_select_the_same_slot` |
| Membership confirmation and later service replacement leave historical cluster totals and coverage unchanged | `python scripts/check.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_confirmation_and_replacement_do_not_rewrite_historical_totals` |

## Surface

[Access](../access/README.md#surface) serves `GET /`, `GET /assets/overview.css`, and `GET /assets/timeline.js`; [Registration](../registration/README.md#surface) serves `GET /sparks/{agentId}`. Overview owns the URL selection parameter and interactive timeline controls rendered inside those pages:

| Entry point | Authorization | Side effects | Response |
|---|---|---|---|
| `?at=BOOT.SLOT` query parameter on `/` and `/sparks/{agentId}` | Authenticated administrator session | Restores or expires the selected Hub observation slot in `window.cendele.history` and updates dashboard links and location via `window.history.replaceState` | Displays exact readings for that Hub boot and slot, or returns to live mode with `"Selection expired. Showing live readings."` in `#selection-notice` |
| `#timeline` range slider (`input`, `click`, `keydown` `End`) | Authenticated administrator session | Selects the chosen Hub observation slot in `window.cendele.history` while `window.cendele.connected` is `true` | Updates `#view-time`, `aria-valuetext`, `.marker` paths, indicators, card readings, and `?at=BOOT.SLOT` links |
| `#earlier` and `#later` step buttons | Authenticated administrator session | Steps the selected slot by `-1` or `+1` second within `[oldest, now]` while connected | Updates selected readings and disables at window bounds or on disconnect |
| `#back-live` button | Authenticated administrator session | Clears the selected slot (`history.select(null)`), strips `?at=`, and focuses `#timeline` with `{preventScroll: true}` | Resumes live updates and hides `#back-live` |
| `<details class="hardware">` toggle on overview Spark cards | Authenticated administrator session | Toggles client-side disclosure state only | Expands or collapses the per-Spark memory history graph and full per-port network list |

## Architectural decisions

- [Keep one selected second across the dashboard](../../adr/0008-shared-selection.md)
- [Show one representative engine and the busiest port on the overview](../../adr/0900-representative-engine-and-busiest-port.md)

## Topics

- [Compare a selected second](timeline.md): Synchronized 15-minute overview and Spark detail timeline, `?at=BOOT.SLOT` selection, trace rules, interactive controls, responsive breakpoints, and loss presentation.
