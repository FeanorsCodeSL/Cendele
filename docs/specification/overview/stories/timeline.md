# Trace one slowdown from desktop or phone
[Overview](../README.md) · [User stories](../../stories.md)

Product contract for selecting a slowdown on the shared 15-minute timeline and comparing service performance with each Spark's hardware readings across desktop, tablet, and phone screens.

## User Stories

### Trace a slowdown on the shared timeline

#### VIEW-01 — Follow one slowdown across machines

**Story.** As the administrator, I want to select a moment on the overview and open any Spark at that same moment on a phone or desktop, so that I can compare a slowdown with each machine's readings.

- **AC1:** Given live readings are arriving from three Sparks, when I select a moment on the timeline with a pointer, touch, or keyboard and later choose **Back to live**, then the dashboard pins that exact second and displays its generation rate, first-token latency, request queue, KV cache use, and machine readings, and **Back to live** returns the view to live readings.
- **AC2:** Given I have selected a slowdown second on the overview, when I open a Spark's detail page and return to the overview, then both pages display the exact same selected second, time label, and that Spark's readings for that second.
- **AC3:** Given one Spark missed reporting at the selected second, when I inspect that Spark on the overview and on its detail page, then the dashboard marks its reading as a gap without substituting a nearby value and breaks its GPU activity line across the missing interval.
- **AC4:** Given a Spark has a very long display name, when I view the overview, open a Spark's detail page, and return at 320, 390, 768, and 1,376 pixel screen widths, then the long display name is shown, selected readings and navigation continue working, and neither page overflows horizontally.
- **AC5:** Given I am viewing the dashboard on a live or selected second, when my browser loses contact with the Hub and later reconnects, then the dashboard shows a Hub-disconnected warning with the last update time without appearing live or marking the Sparks offline, and reconnection restores live readings or retains a still-valid selection.
- **AC6:** Given I have selected a past second on the timeline, when one Spark stops reporting long enough to go offline while another stays online, then the dashboard displays the live offline and online contact warnings on the Spark cards while continuing to show the historical readings for the selected second.
- **AC7:** Given my selected second ages out of the 15-minute window or I open a link from another Hub run, when the dashboard updates, then it announces that the selection expired, clears the selection, and returns to live readings.
- **AC8:** Given two services are running and an uncertain worker match is confirmed and later replaced by a new service run, when I inspect moments from before confirmation and before replacement, then each historical second retains its original cluster total and included-versus-excluded service coverage.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| VIEW-01 | AC1 | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect`, `tests/live/VIEW-01.py::main` |
| VIEW-01 | AC2 | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/live/VIEW-01.py::main` |
| VIEW-01 | AC3 | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect`, `tests/live/VIEW-01.py::main` |
| VIEW-01 | AC4 | `tests/cases/VIEW-01.py::SharedTimeline.test_select_open_details_and_return_with_a_real_gap_at_every_width`, `tests/live/VIEW-01.py::main` |
| VIEW-01 | AC5 | `tests/cases/VIEW-01.py::SharedTimeline.test_disconnected_recovery_contact_loss_and_selection_expiry`, `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect`, `tests/live/VIEW-01.py::main` |
| VIEW-01 | AC6 | `tests/cases/VIEW-01.py::SharedTimeline.test_disconnected_recovery_contact_loss_and_selection_expiry` |
| VIEW-01 | AC7 | `tests/cases/VIEW-01.py::SharedTimeline.test_disconnected_recovery_contact_loss_and_selection_expiry`, `tests/cases/VIEW-01.py::SharedTimeline.test_another_hub_boot_cannot_select_the_same_slot` |
| VIEW-01 | AC8 | `tests/cases/VIEW-01.py::SharedTimeline.test_confirmation_and_replacement_do_not_rewrite_historical_totals`, `tests/cases/VIEW-01.py::SharedTimeline.test_late_revision_after_decision_replacement_preserves_historical_totals` |
