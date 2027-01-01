# Overview
[System specification](../README.md)

Read this capability for the overview's cluster figures, model rows and speed lines, the synchronized 15-minute overview and Spark detail timeline, URL selection propagation, interactive time controls, responsive layout, and Overview's disconnect and expiry presentation. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

Overview owns the cluster figures, the row and line of every model service, the synchronized 15-minute timeline panel on the cluster overview (`cluster_overview`) and Spark detail (`spark_timeline`) pages, `?at=BOOT.SLOT` selection propagation and restoration, interactive timeline controls and Spark card composition, responsive overview/detail navigation across phone, tablet, and desktop widths, and Overview's presentation of live, selected, expired, and disconnected states.

Browser snapshot polling, `window.cendele.connected`, `#connection-warning`, and `cendele:disconnected` emission belong to [Registration](../registration/contracts.md). Spark contact states (`awaiting`, `online`, `offline`), sensor freshness, and the 900-second window and browser history cache belong to [History](../history/freshness.md) and [Snapshot pagination and browser cache](../history/snapshot.md).

## How it behaves

- Overview and Spark detail share one 15-minute timeline panel (`#monitor`, hidden when zero Sparks exist) and carry an exact [selected second](timeline.md#select-and-compare-a-second) across navigation via `?at=BOOT.SLOT` until the administrator clicks **Back to live** or the slot leaves the retained window.
- The overview shows [each model service](services.md) until its Spark confirms it has stopped. An earlier selection restores that service. The overview presents each service as one row and one speed line, adds up only live speed, requests in progress and queue across eligible services, and says in words what a total leaves out.
- Each chart's selection marker aligns to its own axis and `viewBox` (including the fixed 900-second `900×96` memory-history graph). Collapsed Spark cards summarize their [single busiest network port](timeline.md#hardware-traces-and-card-summaries) and display `"Offline"` and `"Awaiting data"` for live offline and awaiting Sparks (matching expanded hardware panels), `"Gap"` for live contact gaps or missing historical slots, and `"Unavailable"` when no port is reported in the current reading.
- Missing slots and changes of the reported source break SVG lines without substituting nearby values, while [loss and expiry handling](timeline.md#respond-to-losses) disables time controls and reports `"Hub disconnected"` on `cendele:disconnected` (including initial-load failures before any snapshot arrives) and announces expiry in `#selection-notice` without altering independent per-Spark live contact warnings.
- [Responsive layout and breakpoints](timeline.md#responsive-layout-and-breakpoints) keep labels, charts, and long Spark names readable without horizontal scrolling down to 320 CSS pixels.

## Where to change it

| Change | Start in |
|---|---|
| Hub feature dependencies (`history`, `discovery`, `hardware`, `inference`, `membership`) and `overview_panels` / `detail_panels` hooks | `src/overview/feature.json` |
| Blood package manifest | `src/overview/package.blood` |
| Shared timeline header and controls markup, cluster figures, model table and row template, and collapsed Spark card template (`cluster_overview`) | `src/overview/page.blood` |
| Spark detail timeline markup (`spark_timeline`) and detail memory heading template | `src/overview/details.blood` |
| Cluster figures and their note, model rows, speed lines, line styles and emphasis | `src/overview/assets/services.js` |
| Card composition, `?at=BOOT.SLOT` sync and restoration, hardware traces, busiest-port summary, keyboard/pointer controls, and disconnect/expiry handlers | `src/overview/assets/timeline.js` |
| Timeline styling, disconnected visual rules, line hues and patterns, table and card layout, and responsive breakpoints (`950px`, `760px`, `600px`) | `src/overview/assets/overview.css` |

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Compare a selected second](timeline.md) | `src/overview/feature.json`, `src/overview/package.blood`, `src/overview/page.blood`, `src/overview/details.blood`, `src/overview/assets/timeline.js`, `src/overview/assets/overview.css` | `tests/cases/VIEW-01.py`, `tests/live/VIEW-01.py` |
| [Compare every model](services.md) | `src/overview/page.blood`, `src/overview/assets/services.js`, `src/overview/assets/overview.css` | `tests/cases/VIEW-02.py`, `tests/live/VIEW-02.py` |

See the product contracts for [one slowdown](stories/timeline.md) and [every model](stories/models.md) for user acceptance criteria and the [verification playbook](../../agents/verify.md) for runnable Gate 1 and Gate 2 commands.

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| A confirmed stop removes its row and line from live views only | Select an earlier second and return to live | `tests/cases/VIEW-02.py`, `tests/live/FIND-02.py` |
| Exact selected second (`?at=BOOT.SLOT`) and time label survive overview → Spark detail → overview navigation via pointer, touch, and keyboard, markers align to each graph's axis and height (including `.memory-history` when `now - oldest < 899`), and **Back to live** returns to live readings | `python scripts/check.py VIEW-01` and `python scripts/live.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect`, `tests/live/VIEW-01.py::main` |
| A missing slot shows `"Gap"` without substituting a nearby value and breaks the Spark GPU trace into separate path segments, while collapsed `.port-summary` labels live `"Offline"`, `"Awaiting data"`, `"Gap"`, and `"Unavailable"` states accurately | `python scripts/check.py VIEW-01` and `python scripts/live.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect`, `tests/live/VIEW-01.py::main` |
| No horizontal page overflow occurs at 320, 390, 768, and 1,376 CSS pixels even with a 96-character Spark display name | `python scripts/check.py VIEW-01` and `python scripts/live.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/live/VIEW-01.py::main` |
| Browser disconnection (including before the first snapshot succeeds) leaves live state off and shows `"Hub disconnected"` without marking Sparks `"Offline"`, and valid selection or live view recovers on reconnection | `python scripts/check.py VIEW-01` and `python scripts/live.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_disconnected_recovery_contact_loss_and_selection_expiry`, `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect`, `tests/live/VIEW-01.py::main` |
| Live per-Spark contact warnings (`"Offline"`, `"Online"`) stay visible and update while inspecting a historical second | `python scripts/check.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_disconnected_recovery_contact_loss_and_selection_expiry` |
| Expired selections and URLs carrying another Hub boot ID announce expiry in `#selection-notice` (`role="status"`) and return to live view | `python scripts/check.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_disconnected_recovery_contact_loss_and_selection_expiry`, `tests/cases/VIEW-01.py::SharedTimeline.test_another_hub_boot_cannot_select_the_same_slot` |
| Membership confirmation and later service replacement leave historical cluster totals and coverage unchanged | `python scripts/check.py VIEW-01` | `tests/cases/VIEW-01.py::SharedTimeline.test_confirmation_and_replacement_do_not_rewrite_historical_totals` |
| Every included, excluded and earlier service without a confirmed stop has its own row and line, and no service supplies a figure for another | `python scripts/check.py VIEW-02` | `tests/cases/VIEW-02.py::SeveralModels.test_a_mix_of_engines_has_added_figures_and_a_row_and_line_per_model`, `tests/cases/VIEW-02.py::SeveralModels.test_an_excluded_model_stays_visible_and_says_why`, `tests/cases/VIEW-02.py::SeveralModels.test_a_model_that_stops_or_changes_keeps_its_own_line` |
| `Not reported`, `Unavailable`, `Insufficient data` and a measured `0` stay distinct, and an averaged speed is labelled and never added to live speed | `python scripts/check.py VIEW-02` | `tests/cases/VIEW-02.py::SeveralModels.test_a_mix_of_engines_has_added_figures_and_a_row_and_line_per_model`, `tests/cases/VIEW-02.py::SeveralModels.test_several_engine_scopes_add_speed_and_show_the_worst_cache_and_first_token` |
| Thirty services fit every width, 24 have distinct lines and a focused or pointed row brings its line forward | `python scripts/check.py VIEW-02` | `tests/cases/VIEW-02.py::SeveralModels.test_thirty_services_stay_readable_and_a_row_emphasises_its_line` |

## Surface

[Access](../access/README.md#surface) serves `GET /`, `GET /assets/overview.css`, `GET /assets/timeline.js`, and `GET /assets/services.js`; [Registration](../registration/README.md#surface) serves `GET /sparks/{agentId}`. Overview owns the URL selection parameter and interactive timeline controls rendered inside those pages:

| Entry point | Authorization | Side effects | Response |
|---|---|---|---|
| `?at=BOOT.SLOT` query parameter on `/` and `/sparks/{agentId}` | Authenticated administrator session | Restores or expires the selected Hub observation slot in `window.cendele.history` and updates dashboard links and location via `window.history.replaceState` | Displays exact readings for that Hub boot and slot, or returns to live mode with `"Selection expired. Showing live readings."` in `#selection-notice` |
| `#timeline` range slider (`input`, `click`, `keydown` `End`) | Authenticated administrator session | Selects the chosen Hub observation slot in `window.cendele.history` while `window.cendele.connected` is `true` | Updates `#view-time`, `aria-valuetext`, `.marker` paths, cluster figures, model rows, card readings, and `?at=BOOT.SLOT` links |
| `#earlier` and `#later` step buttons | Authenticated administrator session | Steps the selected slot by `-1` or `+1` second within `[oldest, now]` while connected | Updates selected readings and disables at window bounds or on disconnect |
| `#back-live` button | Authenticated administrator session | Clears the selected slot (`history.select(null)`), strips `?at=`, and focuses `#timeline` with `{preventScroll: true}` | Resumes live updates and hides `#back-live` |
| Pointing at, tapping or focusing a model row | Authenticated administrator session | None | Fades every speed line except the one of that row |
| `<details class="hardware">` toggle on overview Spark cards | Authenticated administrator session | Toggles client-side disclosure state only | Expands or collapses the per-Spark memory history graph and full per-port network list |

## Architectural decisions

- [Confirmed departure of a model service (ADR 0017)](../discovery/README.md#architectural-decisions)
- [Keep one selected second across the dashboard](../../adr/0008-shared-selection.md)
- [Show every model service on the overview and the busiest port on each card](../../adr/0015-every-model-on-the-overview.md)

## Topics

- [Compare every model](services.md): Cluster figures, one row and one speed line per model service, line styles, exclusion reasons and missing-reading words.
- [Compare a selected second](timeline.md): Synchronized 15-minute overview and Spark detail timeline, `?at=BOOT.SLOT` selection, trace rules, interactive controls, responsive breakpoints, and loss presentation.
