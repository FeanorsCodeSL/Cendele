# Read each Spark’s hardware without double-counting memory
[Hardware](../README.md) · [User stories](../../stories.md)

This contract defines what the administrator can observe about each Spark's memory, pressure, GPU, NVIDIA driver, thermal, and network hardware, and about the memory Cendelë itself uses, on the overview and Spark detail pages, and names the tests that prove each criterion.

## User Stories

### Read Spark hardware and link traffic

#### HOST-01 — Locate a hardware bottleneck

**Story.** As the administrator, I want to compare GPU activity, available and total shared memory, memory stalls, temperatures, GPU-reported power, and separate Ethernet and RDMA traffic across the Sparks, so that I can locate which machine is under pressure without mistaking missing readings for zero or double-counting shared memory.

- **AC1:** Given a Spark reporting unified memory, ten-second memory stalls, GPU activity, GPU-reported power, and GPU and system temperatures, when I view the overview or that Spark's detail page, then I see one shared memory pool (available and total) unchanged by GPU readings, GPU power labeled separately as GPU-reported power in watts, temperatures in degrees Celsius, and measured zeros kept distinct from invalid or unavailable readings.
- **AC2:** Given a Spark with Ethernet and RDMA ports, when I inspect its network section on the overview or detail page, then Ethernet interfaces and each RDMA port are shown separately without combining overlapping traffic, RDMA ports show their link state while Ethernet interfaces omit link state, the virtual ports of containers are left out and never hide a physical port, traffic rates appear in MiB/s with tiny nonzero rates shown as below 0.01 MiB/s, and unsafe labels or extra interfaces beyond the allowed limit are isolated.
- **AC3:** Given a port on its first observation, after a counter decrease, after an interface replacement, with one unreadable direction, or with a non-advancing clock, when the next sample is processed and displayed, then the affected direction shows a gap instead of zero while unaffected directions and ports continue reporting measured zero or live transfer rates.
- **AC4:** Given a Spark whose GPU library is unavailable, whose system temperature or one network counter cannot be read, or whose power query stalls past the collection deadline, when readings arrive on the one-second schedule, then unavailable fields show as unavailable or absent without delaying or hiding the remaining sensors, a blocked probe is not duplicated, and late results from an earlier tick are discarded before fresh readings resume.
- **AC5:** Given a Spark using shared-driver GPU telemetry, when the agent first attaches, encounters an out-of-range GPU reading, stops receiving timestamp updates past the freshness timeout, or later receives a newer timestamp, then initial and expired shared GPU readings are withheld without hiding unaffected sensors, an out-of-range field is dropped while valid fields continue, and fresh timestamps restore GPU reporting.
- **AC6:** Given a Spark whose GPU driver temperature is unavailable or whose shared GPU telemetry has expired, when the machine exposes a GPU thermal zone sensor, then the dashboard displays that thermal zone reading as the GPU temperature while unavailable GPU metrics remain marked unavailable.

#### HOST-02 — Know which driver is read and how

**Story.** As the administrator, I want every Spark on an official 580 driver to be read the light way and to see its driver, so that monitoring stays small after an update and I know when it does not.

- **AC1:** Given a Spark running one of the eight 580 drivers delivered to DGX Spark, when the agent reports, then GPU activity, GPU-reported power and GPU temperature appear without loading NVIDIA's management library.
- **AC2:** Given a Spark running a 580 driver that is not on the list, when the agent starts, then it tries the known arrangements for about ten seconds without missing a report and keeps showing the GPU temperature from the thermal sensor. When one arrangement fits, GPU readings appear and the driver is marked "not yet verified". When none fits, readings come from NVIDIA's management library and the dashboard says so.
- **AC3:** Given a Spark running driver 590 or later, when I view it, then the dashboard shows "unsupported driver" and readings from NVIDIA's management library.
- **AC4:** Given a Spark whose agent reports its driver, when I view the overview or its detail page, live or at a selected second, then I see the driver version and how it is read at that moment. A Spark whose agent does not report a driver shows no driver line.

#### HOST-03 — See what monitoring costs

**Story.** As the administrator, I want to see how much memory Cendelë uses on each Spark, so that I can confirm that it stays small.

- **AC1:** Given a Spark whose agent reports its own memory, when I view the overview or its detail page, live or at a selected second, then I see "Cendelë memory" in MiB as it was at that moment, and the detail page says that it covers the monitoring agent on that Spark, including system libraries it shares with other programs.
- **AC2:** Given a Spark whose agent does not report its own memory, when I view it, then "Cendelë memory" reads "Unavailable", never zero.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| HOST-01 | AC1 | `tests/blood/hardware/agent/hardware_tests.blood`: `test "HOST-01 tracks some avg10 only and keeps zero distinct from invalid pressure"`, `test "HOST-01 adds GPU readings without changing Linux memory or confusing watts with milliwatts"`; `tests/cases/HOST-01.py`: `Hardware.test_overview_and_detail_show_one_shared_pool_and_each_transport_with_units`; `tests/live/HOST-01.py`: `main` |
| HOST-01 | AC2 | `tests/blood/hardware/agent/hardware_tests.blood`: `test "HOST-01 divides deltas by monotonic elapsed and counts four bytes per RDMA unit only"`, `test "HOST-01 isolates an unsafe link label or interface and never exceeds admission limits"`; `tests/cases/HOST-01.py`: `Hardware.test_native_driver_first_sample_transfer_and_independent_reset`, `Hardware.test_container_interfaces_never_hide_a_physical_port`, `Hardware.test_overview_and_detail_show_one_shared_pool_and_each_transport_with_units`; `tests/live/HOST-01.py`: `main` |
| HOST-01 | AC3 | `tests/blood/hardware/agent/hardware_tests.blood`: `test "HOST-01 gaps a first sample, counter reset, missing direction, replacement and invalid clock"`; `tests/cases/HOST-01.py`: `Hardware.test_native_driver_first_sample_transfer_and_independent_reset`, `Hardware.test_denied_thermal_zone_missing_nvml_and_one_denied_counter`, `Hardware.test_overview_and_detail_show_one_shared_pool_and_each_transport_with_units` |
| HOST-01 | AC4 | `tests/cases/HOST-01.py`: `Hardware.test_denied_thermal_zone_missing_nvml_and_one_denied_counter`, `Hardware.test_a_blocked_power_query_is_not_duplicated_and_late_results_are_discarded`; `tests/live/HOST-01.py`: `main` |
| HOST-01 | AC5 | `tests/cases/HOST-01.py`: `Hardware.test_shared_gpu_counters_require_fresh_valid_data_and_recover` |
| HOST-01 | AC6 | `tests/blood/hardware/agent/hardware_tests.blood`: `test "HOST-01 adds GPU readings without changing Linux memory or confusing watts with milliwatts"`; `tests/cases/HOST-01.py`: `Hardware.test_denied_thermal_zone_missing_nvml_and_one_denied_counter`, `Hardware.test_shared_gpu_counters_require_fresh_valid_data_and_recover`; `tests/live/HOST-01.py`: `main` |
| HOST-02 | AC1 | `tests/cases/HOST-02.py`: `DriverSelection.test_every_listed_driver_reads_its_own_arrangement_without_the_library` |
| HOST-02 | AC2 | `tests/cases/HOST-02.py`: `DriverSelection.test_an_unlisted_580_driver_settles_on_whichever_arrangement_fits`, `DriverSelection.test_a_frozen_page_never_passes_the_trial`, `DriverSelection.test_the_trial_accepts_a_page_before_its_limit_and_refuses_it_at_the_limit` (runs `tests/native/hardware/trial.c`), `DriverSelection.test_a_page_that_fits_neither_arrangement_hands_over_to_the_library`, `DriverDisplay.test_live_and_selected_seconds_show_the_driver_that_was_read_then`; `tests/live/HOST-02.py`: `main` |
| HOST-02 | AC3 | `tests/cases/HOST-02.py`: `DriverSelection.test_another_branch_uses_the_library_and_never_opens_the_page`, `DriverDisplay.test_live_and_selected_seconds_show_the_driver_that_was_read_then`; `tests/live/HOST-02.py`: `main` |
| HOST-02 | AC4 | `tests/blood/hardware/agent/hardware_tests.blood`: `test "HOST-02 reports a driver only when its version, source and support are all known"`; `tests/cases/HOST-02.py`: `DriverSelection.test_installed_module_and_product_decide_support_and_a_refused_page_falls_back`, `DriverDisplay.test_live_and_selected_seconds_show_the_driver_that_was_read_then`; `tests/live/HOST-02.py`: `main` |
| HOST-03 | AC1 | `tests/blood/registration/agent/sampler_tests.blood`: `test "HOST-03 reads the agent's own resident memory in bytes and never reports an unusable value as zero"`; `tests/cases/HOST-03.py`: `AgentReading.test_every_report_carries_the_resident_memory_of_the_agent_process`, `AgentMemoryDisplay.test_live_and_selected_seconds_show_it_and_an_older_agent_reads_unavailable`; `tests/live/HOST-03.py`: `main` |
| HOST-03 | AC2 | `tests/blood/registration/hub/contracts_tests.blood`: `test "HOST-03 agent memory survives re-encoding, stays absent for older agents and refuses zero"`; `tests/cases/HOST-03.py`: `AgentMemoryDisplay.test_live_and_selected_seconds_show_it_and_an_older_agent_reads_unavailable`; `tests/live/HOST-03.py`: `main` |
