# Read each Spark’s hardware without double-counting memory
[Hardware](../README.md) · [User stories](../../stories.md)

This contract defines what the administrator can observe about each Spark's memory, pressure, GPU, thermal, and network hardware on the overview and Spark detail pages, and names the tests that prove each criterion.

## User Stories

### Read Spark hardware and link traffic

#### HOST-01 — Locate a hardware bottleneck

**Story.** As the administrator, I want to compare GPU activity, available and total shared memory, memory stalls, temperatures, GPU-reported power, and separate Ethernet and RDMA traffic across the Sparks, so that I can locate which machine is under pressure without mistaking missing readings for zero or double-counting shared memory.

- **AC1:** Given a Spark reporting unified memory, ten-second memory stalls, GPU activity, GPU-reported power, and GPU and system temperatures, when I view the overview or that Spark's detail page, then I see one shared memory pool (available and total) unchanged by GPU readings, GPU power labeled separately as GPU-reported power in watts, temperatures in degrees Celsius, and measured zeros kept distinct from invalid or unavailable readings.
- **AC2:** Given a Spark with Ethernet and RDMA ports, when I inspect its network section on the overview or detail page, then Ethernet interfaces and each RDMA port are shown separately without combining overlapping traffic, RDMA ports show their link state while Ethernet interfaces omit link state, traffic rates appear in MiB/s with tiny nonzero rates shown as below 0.01 MiB/s, and unsafe labels or extra interfaces beyond the allowed limit are isolated.
- **AC3:** Given a port on its first observation, after a counter decrease, after an interface replacement, with one unreadable direction, or with a non-advancing clock, when the next sample is processed and displayed, then the affected direction shows a gap instead of zero while unaffected directions and ports continue reporting measured zero or live transfer rates.
- **AC4:** Given a Spark whose GPU library is unavailable, whose system temperature or one network counter cannot be read, or whose power query stalls past the collection deadline, when readings arrive on the one-second schedule, then unavailable fields show as unavailable or absent without delaying or hiding the remaining sensors, a blocked probe is not duplicated, and late results from an earlier tick are discarded before fresh readings resume.
- **AC5:** Given a Spark using shared-driver GPU telemetry, when the agent first attaches, encounters an out-of-range GPU reading, stops receiving timestamp updates past the freshness timeout, or later receives a newer timestamp, then initial and expired shared GPU readings are withheld without hiding unaffected sensors, an out-of-range field is dropped while valid fields continue, and fresh timestamps restore GPU reporting.
- **AC6:** Given a Spark whose GPU driver temperature is unavailable or whose shared GPU telemetry has expired, when the machine exposes a GPU thermal zone sensor, then the dashboard displays that thermal zone reading as the GPU temperature while unavailable GPU metrics remain marked unavailable.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| HOST-01 | AC1 | `tests/blood/hardware/agent/hardware_tests.blood`: `test "HOST-01 tracks some avg10 only and keeps zero distinct from invalid pressure"`, `test "HOST-01 adds GPU readings without changing Linux memory or confusing watts with milliwatts"`; `tests/cases/HOST-01.py`: `Hardware.test_overview_and_detail_show_one_shared_pool_and_each_transport_with_units`; `tests/live/HOST-01.py`: `main` |
| HOST-01 | AC2 | `tests/blood/hardware/agent/hardware_tests.blood`: `test "HOST-01 divides deltas by monotonic elapsed and counts four bytes per RDMA unit only"`, `test "HOST-01 isolates an unsafe link label or interface and never exceeds admission limits"`; `tests/cases/HOST-01.py`: `Hardware.test_native_driver_first_sample_transfer_and_independent_reset`, `Hardware.test_overview_and_detail_show_one_shared_pool_and_each_transport_with_units`; `tests/live/HOST-01.py`: `main` |
| HOST-01 | AC3 | `tests/blood/hardware/agent/hardware_tests.blood`: `test "HOST-01 gaps a first sample, counter reset, missing direction, replacement and invalid clock"`; `tests/cases/HOST-01.py`: `Hardware.test_native_driver_first_sample_transfer_and_independent_reset`, `Hardware.test_denied_thermal_zone_missing_nvml_and_one_denied_counter`, `Hardware.test_overview_and_detail_show_one_shared_pool_and_each_transport_with_units` |
| HOST-01 | AC4 | `tests/cases/HOST-01.py`: `Hardware.test_denied_thermal_zone_missing_nvml_and_one_denied_counter`, `Hardware.test_a_blocked_power_query_is_not_duplicated_and_late_results_are_discarded`; `tests/live/HOST-01.py`: `main` |
| HOST-01 | AC5 | `tests/cases/HOST-01.py`: `Hardware.test_shared_gpu_counters_require_fresh_valid_data_and_recover` |
| HOST-01 | AC6 | `tests/blood/hardware/agent/hardware_tests.blood`: `test "HOST-01 adds GPU readings without changing Linux memory or confusing watts with milliwatts"`; `tests/cases/HOST-01.py`: `Hardware.test_denied_thermal_zone_missing_nvml_and_one_denied_counter`, `Hardware.test_shared_gpu_counters_require_fresh_valid_data_and_recover`; `tests/live/HOST-01.py`: `main` |
