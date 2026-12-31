# Hardware readings
[Hardware](README.md) · [System specification](../README.md)

Read this for how the agent schedules bounded Linux hardware probes, reads memory pressure and ACPI thermal zones, how the agent measures its own memory, and how both populate `Measurement` fields defined in [Shared wire, hook, and browser contracts](../registration/contracts.md). GPU backend selection lives in [GPU telemetry source selection](gpu.md), and link counter derivation and browser display live in [Network port rates and display](network.md).

## Unified memory and probe pool

- The common sampler in `src/registration/sampler.blood` reads `/proc/meminfo` once per tick for `Measurement.memory_total` and `Measurement.memory_available` (see [Observation reporting and admission](../registration/reporting.md)). Hardware probes never add separate GPU allocations to host memory.
- `src/hardware/feature.json` wires three agent lifecycle hooks (`start_collectors`, `begin_collection`, `collect_extra`) to the FFI bindings in `src/hardware/hardware.ffi` (`agent_hardware_start`, `agent_hardware_begin`, `agent_hardware_finish`, `agent_hardware_driver`, `agent_hardware_read`).
- `src/hardware/native/hardware.c` owns eight fixed probes in `probes[]`: `"gpu_pct"`, `"gpu_milliwatts"`, and `"gpu_celsius"` (`hardware_nvml`), `"TSOC"` and `"TGPU"` (`hardware_thermal`), `"pressure"` (`hardware_pressure`), `"rdma"` (`hardware_rdma`), and `"ethernet"` (`hardware_ethernet`).
- Each probe holds a double buffer `data[2][HARDWARE_CAPACITY]` (`HARDWARE_CAPACITY = 8192` bytes in `src/hardware/native/hardware.h`). Flipping `slot ^= 1` each tick preserves the prior tick's raw text in `data[slot ^ 1]` for delta calculations.

## Agent memory

- `collect` in `src/registration/sampler.blood` reads `/proc/self/status` once per tick, after `/proc/meminfo`, and `read_agent_memory` takes `VmRSS` as `Measurement.agent_memory` in bytes. The read uses no probe thread and keeps no buffer between ticks.
- `VmRSS` counts every resident page of the agent process, including pages of system libraries it shares with other programs, so the memory freed by stopping the agent is smaller. It covers the agent only, not the Hub.
- `hardware_panel` in `src/hardware/panel.blood` renders it as `Cendelë memory` in its own `<dl class="agent-memory">` between the sensors and the driver line. The detail page adds one sentence that says what it measures.
- `hardware.js` applies the same rules as for the other sensors: `Unavailable` when the agent does not send it, `Gap` for a missed second, `Stale · N s` from 3,000 ms, and `Offline` for an offline Spark. It has no trend line.

## Flow

1. At agent startup, `Agent.hardware_start()` calls `agent_hardware_start` in `src/hardware/native/hardware.c`, which identifies the NVIDIA driver, then spawns and detaches one POSIX thread running `sample()` for each of the eight probes and sets `probe->enabled = true` on creation success. No management subprocess is started on any tick.
2. On every one-second tick, `src/registration/sampler.blood` computes `deadline_ns = now + 500000000` (500 ms) and invokes `begin_collection`, which calls `Agent.hardware_begin(tick, hardware_budget(deadline_ns))`. `hardware_budget` in `src/hardware/linux.blood` returns `deadline - std.sys.Clock.now()` or `0` when already past deadline.
3. `agent_hardware_begin` locks `lock`, records `deadline = hardware_now() + budget` using `CLOCK_MONOTONIC`, updates `current_tick`, resets `pending` to `0`, toggles `slot ^= 1`, clears `probe->data[slot][0] = 0` for every probe, dispatches each enabled non-`busy` probe when `budget > 0` (`probe->tick = tick`, `probe->busy = true`, `++pending`), and broadcasts `begin`. Any probe still `busy` from an earlier tick is not dispatched again, leaving its current slot empty.
4. Each awakened worker calls `probe->read(probe->name, result, sizeof result)` outside `lock`, re-acquires `lock`, copies `result` into `probe->data[slot]` only when `tick == current_tick && hardware_now() < deadline`, clears `probe->busy`, and signals `completed` when `--pending == 0`. Results that finish past the deadline or on a later tick are discarded.
5. After reading `/proc/meminfo`, the sampler invokes `collect_extra`, which calls `collect_hardware(mut sample, deadline_ns)` in `src/hardware/linux.blood`. `collect_hardware` calls `Agent.hardware_finish(hardware_budget(deadline_ns))`, clamping `deadline` to `min(deadline, hardware_now() + budget)`, waiting via `pthread_cond_clockwait(&completed, &lock, CLOCK_MONOTONIC, &end)` until `pending == 0` or the deadline elapses, and setting `deadline = 0` so late probes cannot write into `data[slot]`.
6. `collect_hardware` reads each slot through `hardware_source(name, previous)` (allocating an `8192`-byte `Vec<u8>`, calling `Agent.hardware_read`, and decoding UTF-8 with `""` fallback) and populates `Observation.driver` (see [GPU telemetry source selection](gpu.md#driver-identification)) and `Measurement`:
   - `memory_stall_pct` via `memory_stall(hardware_source("pressure"))`.
   - `system_celsius` via `sensor_number(hardware_source("TSOC"), 1000.0, -273.15, 1000.0)`.
   - `gpu_pct`, `gpu_watts`, and `gpu_celsius` via `read_gpu` in `src/hardware/nvml.blood` with `"TGPU"` as the thermal fallback (see [GPU telemetry source selection](gpu.md)).
   - `network` via `append_paths` in `src/hardware/network.blood` for `"rdma"` followed by `"ethernet"` (see [Network port rates and display](network.md)).

## Linux PSI and thermal probes

- `hardware_read_value(base, entry, out, capacity)` in `src/hardware/native/linux.c` builds `<base>/<entry>` in a `256`-byte path buffer, opens it with `O_RDONLY | O_CLOEXEC`, performs one `read()` up to `capacity` bytes, rejects errors or reads that reach `capacity` bytes (truncation guard), strips trailing `\n` characters, and clears `out` on empty or failed reads.
- `hardware_pressure` reads `/proc/pressure/memory`. `memory_stall` in `src/hardware/linux.blood` splits lines on whitespace, inspects only lines whose first token equals `"some"` (ignoring `"full"`), finds the token starting with `"avg10="`, and parses `item[6..]` through `sensor_number(..., 1.0, 0.0, 100.0)`. Measured `0.0` is preserved; `"avg100="`, `NaN`, or out-of-range values return `.None`.
- `hardware_thermal` scans `/sys/class/thermal` for directory names starting with `"thermal_zone"` whose length is at most `24` characters. For each zone it reads `device/path` into a `256`-byte buffer, extracts the suffix after the last `.` via `strrchr(path, '.')` (or the entire value when no `.` appears, so `\_SB_.TSOC` yields `TSOC` and `\_SB_.TGPU` yields `TGPU`), and on the first zone matching `source` (`"TSOC"` or `"TGPU"`) whose `temp` file reads cleanly (millidegrees Celsius), writes `temp` into `out` and stops scanning. Each probe thread keeps the directory it found and reads only that zone while its `device/path` still names the source; otherwise it scans again.
- `sensor_number(text, divisor, low, high)` in `src/hardware/linux.blood` parses `text` via `std.num.parse_f64`, divides by `divisor`, and validates finiteness and inclusive bounds via `in_range` from `src/registration/contracts.blood`, returning `.None` on any parse, finiteness, or range failure.

## Limits

- Eight fixed detached probe threads (`probes[]` in `src/hardware/native/hardware.c`); at most one active call per probe.
- 500 ms monotonic collection deadline per tick (`now + 500000000` ns in `src/registration/sampler.blood`); late results are discarded.
- `HARDWARE_CAPACITY` is `8192` bytes per probe slot (`data[2][8192]`); `agent_hardware_read` returns `0` if a probe string exceeds caller capacity, and `hardware_read_value` fails closed on reads reaching `capacity` bytes or paths reaching `256` bytes.
- Thermal-zone directory names must start with `thermal_zone` and be at most `24` characters (`directory` buffer `128` bytes, `device/path` buffer `256` bytes).
- Valid numeric ranges: `memory_stall_pct` in `[0.0, 100.0]` %; `system_celsius` and `TGPU` thermal fallback in `[-273.15, 1000.0]` °C (millidegrees divided by `1000.0`).
- Missing files, denied permissions, parse errors, and timeouts leave only the affected field absent.

## Decision

[Isolate optional hardware probes and report shared memory once](../../adr/0004-optional-hardware-probes.md)
