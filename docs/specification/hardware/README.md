# Hardware
[System specification](../README.md)

Read this for bounded Linux memory-pressure and thermal probes, DGX Spark shared-driver vs dynamic NVML GPU telemetry selection, Ethernet and RDMA port rate calculation, and per-Spark hardware presentation. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

The optional agent hardware collectors for memory stalls, ACPI thermal zones, GPU activity, GPU-reported power, GPU temperature, and Ethernet and RDMA network counters, together with the per-Spark hardware panel rendered on the overview and Spark detail pages (`src/hardware/**`).

## How it behaves

- The common sampler in `src/registration/sampler.blood` reads `/proc/meminfo` once per tick for `memory_total` and `memory_available`, and [bounded Linux probes](readings.md) add ten-second memory stalls (`some avg10`) and ACPI thermal zones (`TSOC`, `TGPU`) within a 500 ms deadline without spawning per-tick subprocesses.
- [GPU telemetry source selection](gpu.md) chooses once per agent process between NVIDIA's read-only `RM_USER_SHARED_DATA` page on a matching DGX Spark driver and dynamic `libnvidia-ml.so.1`, validates units and ranges, withholds initial or expired shared counters after 1.5 s on the host monotonic clock, and falls back to `TGPU` when GPU temperature is absent.
- [Network port rates and display](network.md) reads Ethernet and RDMA sysfs counters separately (retaining `link` state only on RDMA), derives monotonic byte rates with reset and first-sample gaps, and renders sensor values, stale markers, and sorted per-port tables on each Spark card and detail page.

## Where to change it

| Change | Start in |
|---|---|
| Package manifest, Hub/agent staging, and FFI declarations | `src/hardware/package.blood`, `src/hardware/feature.json`, `src/hardware/hardware.ffi` |
| Bounded probe worker pool and double buffer | `src/hardware/native/hardware.h`, `src/hardware/native/hardware.c` |
| Linux PSI pressure, thermal-zone reads, and tick assembly | `src/hardware/linux.blood`, `src/hardware/native/linux.c` |
| DGX Spark shared-driver and dynamic NVML GPU backends | `src/hardware/native/gb10.c`, `src/hardware/native/nvml.c` |
| GPU unit conversion, range checks, and `TGPU` fallback | `src/hardware/nvml.blood` |
| Ethernet and RDMA sysfs sampling and byte-rate derivation | `src/hardware/native/linux.c`, `src/hardware/network.blood` |
| Hardware panel templates, client rendering, and styles | `src/hardware/panel.blood`, `src/hardware/assets/hardware.js`, `src/hardware/assets/hardware.css` |

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Hardware readings](readings.md) | `src/hardware/linux.blood`, `src/hardware/native/hardware.h`, `src/hardware/native/hardware.c`, `src/hardware/native/linux.c` | `tests/blood/hardware/agent/hardware_tests.blood`, `tests/cases/HOST-01.py`, `tests/live/HOST-01.py` |
| [GPU telemetry source selection](gpu.md) | `src/hardware/nvml.blood`, `src/hardware/native/gb10.c`, `src/hardware/native/nvml.c`, `deploy/hub/Dockerfile`, `scripts/build.py` | `tests/blood/hardware/agent/hardware_tests.blood`, `tests/cases/HOST-01.py`, `tests/live/HOST-01.py` |
| [Network port rates and display](network.md) | `src/hardware/native/linux.c`, `src/hardware/network.blood`, `src/hardware/panel.blood`, `src/hardware/assets/hardware.js`, `src/hardware/assets/hardware.css` | `tests/blood/hardware/agent/hardware_tests.blood`, `tests/cases/HOST-01.py`, `tests/live/HOST-01.py` |

Product contract: [Read each Spark's hardware without double-counting memory](stories/readings.md). Live verification procedure: [Verification playbook](../../agents/verify.md).

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| Unified memory is counted once without adding GPU allocations, and GPU watts are scaled from milliwatts and labeled separately as GPU-reported power | Verify `memory_total` and `memory_available` stay unchanged when GPU values arrive, `gpu_watts` divides milliwatts by 1,000, and `/` and `/sparks/{agentId}` render `Unified memory total` and `GPU-reported power` | `test "HOST-01 adds GPU readings without changing Linux memory or confusing watts with milliwatts"`, `Hardware.test_overview_and_detail_show_one_shared_pool_and_each_transport_with_units`, `tests/live/HOST-01.py::main` |
| Memory pressure tracks only `some avg10` and keeps measured `0` distinct from invalid readings | Feed `full` lines, `avg100=`, `NaN`, out-of-range numbers, and `0.00` into `memory_stall` | `test "HOST-01 tracks some avg10 only and keeps zero distinct from invalid pressure"` |
| Missing NVML, denied thermal or counter files, and blocked probes never hide unaffected readings or stall the one-second schedule | Deny NVML, `TSOC`, and one RDMA counter or block power queries for 2.7 s; confirm unaffected readings report, `TGPU` supplies GPU temperature, blocked probes are not duplicated, and late results are discarded | `Hardware.test_denied_thermal_zone_missing_nvml_and_one_denied_counter`, `Hardware.test_a_blocked_power_query_is_not_duplicated_and_late_results_are_discarded`, `tests/live/HOST-01.py::main` |
| Shared GB10 GPU counters withhold initial attach values, drop invalid fields without hiding valid ones, expire after 1.5 s without timestamp progress (falling back to `TGPU`), and recover on a newer timestamp | Drive the `/sys/class/gb10` fixture across initial attach, advance, out-of-range busy percent, 1.5 s expiry, and later timestamp advance using the fixture's shared timestamp | `Hardware.test_shared_gpu_counters_require_fresh_valid_data_and_recover` |
| Ethernet and RDMA ports stay separate, RDMA scales 4-byte units and carries link state while Ethernet omits link state, and first samples, resets, `ifindex` changes, missing directions, and invalid clocks yield gaps within admission limits | Verify Ethernet vs RDMA scaling, link states, `<0.01 MiB/s` formatting, reset gaps, unsafe-label isolation, and the 32-path cap | `test "HOST-01 divides deltas by monotonic elapsed and counts four bytes per RDMA unit only"`, `test "HOST-01 gaps a first sample, counter reset, missing direction, replacement and invalid clock"`, `test "HOST-01 isolates an unsafe link label or interface and never exceeds admission limits"`, `Hardware.test_native_driver_first_sample_transfer_and_independent_reset`, `Hardware.test_overview_and_detail_show_one_shared_pool_and_each_transport_with_units` |

## Surface

Hardware exposes no standalone entry point of its own; [Access](../access/README.md) serves its page shell and static assets, [Registration](../registration/README.md) invokes its agent collector hooks and serves its snapshot fields, and [Overview](../overview/README.md) hosts its cards and timeline views.

## Architectural decisions

- [Isolate optional hardware probes and report shared memory once](../../adr/0004-optional-hardware-probes.md)
- [Read shared telemetry on a matching DGX Spark driver](../../adr/0011-spark-driver-telemetry.md)

## Topics

- [Hardware readings](readings.md): Bounded Linux memory-pressure and thermal-zone probes, eight-thread double-buffered collection, and unified memory handoff.
- [GPU telemetry source selection](gpu.md): DGX Spark `RM_USER_SHARED_DATA` reads, monotonic freshness expiry, dynamic NVML fallback, and unit/range checks.
- [Network port rates and display](network.md): Ethernet and RDMA sysfs counters, monotonic byte-rate derivation, reset gaps, and per-Spark hardware panel rendering.
