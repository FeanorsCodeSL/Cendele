# Keep an honest rolling timeline through outages
[History](../README.md) · [User stories](../../stories.md)

This product contract defines the user-visible rolling fifteen-minute timeline and missing-data warning behavior proven by automated and live tests; read it to confirm what the administrator can observe on the dashboard and which tests verify each criterion.

## User Stories

### Inspect history and identify missing readings

#### LIVE-01 — See the last fifteen minutes

**Story.** As the administrator, I want a shared fifteen-minute view that refreshes once a second even when I open several tabs, so that I can compare changes without extra work on the Sparks.

- **AC1:** Given a reporting Spark viewed across multiple tabs or viewers, when one minute passes or the number of viewers changes across a fifteen-minute run, then every viewer sees the same readings and the same time label for each second without triggering extra reports from the Spark, and no telemetry is written to Hub disk storage.
- **AC2:** Given a Spark reporting continuously past fifteen minutes, when the rolling window advances past the fifteen-minute retention limit, then the Hub retains only the newest 900 seconds and expires older readings.
- **AC3:** Given a Spark whose consecutive one-second reports experience up to one second of arrival jitter, a missed report, a same-second replacement, or a duplicate or stale report, when the Hub records those reports, then brief jitter stays aligned on the shared timeline without false gaps, a missed report leaves a blank second, a newer report for the same second replaces the older reading, and duplicate or superseded reports are rejected without refreshing contact time.
- **AC4:** Given a viewer whose saved timeline position is invalid, expired, or from a prior Hub run, or a large history window read while another viewer is stalled, when updates are requested, then an invalid or expired position triggers a full replacement of the window, a stalled viewer neither blocks incoming reports nor forces an unbounded single response, and the complete history is delivered across consecutive pages.
- **AC5:** Given registered Sparks with retained history, when the Hub restarts, then every registered Spark remains listed as awaiting data while all charts start empty and reconnecting Sparks must open a fresh reporting session before sending new readings.

#### LIVE-02 — Distinguish a missing reading from a lost Spark

**Story.** As the administrator, I want to see a gap when a reading goes missing, a stale warning after three seconds and an offline warning after ten seconds of silence from a Spark, so that I can trust the difference between zero and missing data.

- **AC1:** Given a newly paired Spark and a Spark reporting a measured zero, when the dashboard shows their readings, then the newly paired Spark is marked awaiting data, the measured zero is displayed as a valid zero reading, and any sensor never reported remains unavailable.
- **AC2:** Given a reporting Spark whose memory reading is omitted while other readings continue, when fewer than three seconds pass and then three seconds pass since the last valid reading, then the omitted reading immediately clears the prior value and leaves a missing-data gap, a stale warning appears at three seconds while the Spark stays online, and the age since the last valid reading is tracked until a fresh reading arrives or the old reading expires from the fifteen-minute window.
- **AC3:** Given a Spark that stops sending all reports while another Spark keeps reporting, when nine seconds pass and then ten seconds pass without a report, then the silent Spark stays online through nine seconds and is marked offline at ten seconds with current readings hidden while the reporting peer stays online; when reports resume, the silent seconds remain blank gaps rather than being filled, and selecting a silent second in the browser shows a gap instead of zero.
- **AC4:** Given a browser viewing an online Spark, when the browser loses contact with the Hub and later reconnects, then the dashboard shows a separate Hub disconnection warning with the last update time without marking the Spark offline, and clears that warning once live updates resume.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| LIVE-01 | AC1 | `RollingWindow.test_rolling_window_is_shared_bounded_and_volatile` (`tests/cases/LIVE-01.py`), `RollingWindow.test_selected_slot_has_one_time_label_across_ticks_cursors_and_viewers` (`tests/cases/LIVE-01.py`), `main` (`tests/live/LIVE-01.py`) |
| LIVE-01 | AC2 | `RollingWindow.test_rolling_window_is_shared_bounded_and_volatile` (`tests/cases/LIVE-01.py`), `main` (`tests/live/LIVE-01.py`) |
| LIVE-01 | AC3 | `receipt jitter keeps consecutive source ticks on the same axis` (`tests/blood/history/hub/window_tests.blood`), `RollingWindow.test_jitter_future_reports_replacement_and_stale_generation` (`tests/cases/LIVE-01.py`), `RollingWindow.test_reanchored_report_preserves_held_future_slot` (`tests/cases/LIVE-01.py`) |
| LIVE-01 | AC4 | `cursor accepts the oldest visible slot and rejects prior and impossible positions` (`tests/blood/history/hub/window_tests.blood`), `RollingWindow.test_jitter_future_reports_replacement_and_stale_generation` (`tests/cases/LIVE-01.py`), `RollingWindow.test_rolling_window_is_shared_bounded_and_volatile` (`tests/cases/LIVE-01.py`), `RollingWindow.test_slow_consumer_cannot_hold_up_reports_or_force_an_unbounded_response` (`tests/cases/LIVE-01.py`) |
| LIVE-01 | AC5 | `RollingWindow.test_rolling_window_is_shared_bounded_and_volatile` (`tests/cases/LIVE-01.py`), `main` (`tests/live/LIVE-01.py`) |
| LIVE-02 | AC1 | `a zero is fresh before the missing interval and ages out of a stale warning` (`tests/blood/history/hub/window_tests.blood`), `MissingReadings.test_silence_is_distinct_from_an_omitted_sensor_a_zero_and_a_new_pairing` (`tests/cases/LIVE-02.py`), `main` (`tests/live/LIVE-02.py`) |
| LIVE-02 | AC2 | `a zero is fresh before the missing interval and ages out of a stale warning` (`tests/blood/history/hub/window_tests.blood`), `MissingReadings.test_silence_is_distinct_from_an_omitted_sensor_a_zero_and_a_new_pairing` (`tests/cases/LIVE-02.py`), `main` (`tests/live/LIVE-02.py`) |
| LIVE-02 | AC3 | `MissingReadings.test_silence_is_distinct_from_an_omitted_sensor_a_zero_and_a_new_pairing` (`tests/cases/LIVE-02.py`), `MissingReadings.check_browser_recovery` (`tests/cases/LIVE-02.py`), `main` (`tests/live/LIVE-02.py`) |
| LIVE-02 | AC4 | `MissingReadings.check_browser_recovery` (`tests/cases/LIVE-02.py`), `main` (`tests/live/LIVE-02.py`) |
