# GPU telemetry source selection
[Hardware](README.md) · [System specification](../README.md)

Read this for NVIDIA driver identification, the two DGX Spark shared-page layouts (`RM_USER_SHARED_DATA`), the trial of unlisted 580 drivers, host-monotonic freshness expiry, dynamic NVML fallback, GPU unit and range validation, and the driver line on the dashboard (`src/hardware/native/driver.c`, `src/hardware/native/gb10.h`, `src/hardware/native/gb10.c`, `src/hardware/native/gb10_layout1.c`, `src/hardware/native/nvml.c`, `src/hardware/nvml.blood`). Probe scheduling and `TGPU` thermal-zone reading live in [Hardware readings](readings.md).

## Layouts and build-time headers

| Layout | Page size | Power stamp / value | Listed drivers |
|---|---|---|---|
| 1 | `2600` | `2416` / `2424` | `580.95.05`, `580.126.09`, `580.142` |
| 2 | `2608` | `2424` / `2432` | `580.159.03`, `580.173.02`, `580.178.04`, `580.196.07`, `580.196.11` |

- Both layouts keep the utilization stamp and value at `1976` / `1984` and the GPU temperature stamp and value at `2296` / `2304`. `src/hardware/native/gb10.h` holds the positions; `layouts[]` and `listed[]` in `src/hardware/native/gb10.c` hold the table and the exact driver list. One opening sequence serves both layouts; only the mapping length differs.
- `GB10_ASSERT_LAYOUT` compares page size, stamp and value positions, and value widths with NVIDIA's `NV00DE_SHARED_DATA` at compile time: `gb10.c` asserts layout 2 against `580.196.07`, and `gb10_layout1.c` asserts layout 1 against `580.142`. Each header needs its own translation unit because both define the same names.
- Stage `driver-headers` in `deploy/hub/Dockerfile` downloads NVIDIA `open-gpu-kernel-modules` tag `580.196.07` and the `cl00de.h` of tag `580.142` (both SHA-256 verified). It extracts `src/common/sdk/nvidia/inc`, `src/common/inc`, `src/nvidia/arch/nvalloc/unix/include`, and `COPYING` to `/driver`, and stores the second header as `/driver/layout1/cl00de.h`.
- When staging the `agent` role with `/driver` present, `scripts/build.py` adds `-DCENDELE_GB10` and appends the four `/driver` include directories; separately, whenever `/transport` exists during `agent` staging, `scripts/build.py` exports `/driver/COPYING` to `/out/nvidia-COPYING`. Passing `--testing` also adds `-DCENDELE_TESTING`. Without `-DCENDELE_GB10`, `gb10.c` keeps the driver list and compiles stubs that refuse the page.

## Driver identification

1. `agent_hardware_start` calls `hardware_identify_driver` in `src/hardware/native/driver.c` before any probe thread starts, so every report from the first tick carries the driver. It reads `/sys/module/nvidia/version` once. When that file is missing, `Observation.driver` is omitted.
2. `support` is `other` unless `/sys/class/dmi/id/product_name` is exactly `NVIDIA_DGX_Spark`; `supported` for a listed version; `unverified` for any other version starting with `580.`; and `unsupported` for every remaining version.
3. `source` starts as `none`. `select_page` in `nvml.c` publishes `shared` or `nvml` under the `publication` lock when a source opens. It stays `none` during a trial and when neither source opens.
4. `collect_hardware` reads `version`, `source` and `support` through `Agent.hardware_driver` after the probes finish. `agent_hardware_driver` takes only the `publication` lock, so a slow library or page never delays the report. `gpu_driver` in `src/hardware/linux.blood` drops a value that `valid_driver` in `src/registration/contracts.blood` would refuse.
5. Under `-DCENDELE_TESTING`, `/sys/class/gb10-version` replaces the installed version and product. When only `/sys/class/gb10` exists, the version is `580.196.07`. The list, layouts, trial and page reads are the production code.

## Source selection flow

1. All three GPU probe threads (`"gpu_pct"`, `"gpu_milliwatts"`, `"gpu_celsius"`) enter `hardware_nvml` in `src/hardware/native/nvml.c`, which calls `select_page` under one `selection` lock. The first caller runs `hardware_open_page` in `gb10.c`. `PAGE_READY` and `PAGE_REFUSED` are final for the process lifetime.
2. A `supported` driver maps its own layout and becomes `PAGE_READY`. An `unverified` driver maps `2608` bytes, or `2600` when that is refused, and becomes `PAGE_ON_TRIAL`. `other`, `unsupported` and a failed mapping become `PAGE_REFUSED`.
3. `map_page` opens `/dev/nvidiactl` (`ctl`), `/dev/nvidia0` (`gpu`), and a second `/dev/nvidiactl` (`view`) with `O_RDWR | O_CLOEXEC`. `map_counters` registers `ctl` on `gpu` (`NV_ESC_REGISTER_FD`), allocates `NV01_ROOT_CLIENT` → `NV01_DEVICE_0` → `NV20_SUBDEVICE_0` → `RM_USER_SHARED_DATA` via `NV_ESC_RM_ALLOC` with `polledDataMask = NV00DE_RUSD_POLL_PERF | NV00DE_RUSD_POLL_POWER | NV00DE_RUSD_POLL_THERMAL`, and maps the shared object onto `view` via `NV_ESC_RM_MAP_MEMORY` (`NVOS33_FLAGS_ACCESS_READ_ONLY`, length of the layout). `read_only_view` maps `view` via `mmap(..., PROT_READ, MAP_SHARED, view, 0)`. `view` is closed; `ctl` and `gpu` remain open while mapped and are closed on failure or rejection. Under `-DCENDELE_TESTING`, an existing `/sys/class/gb10` is mapped instead and refuses any length other than its own size.
4. On `PAGE_REFUSED`, `open_library` calls `dlopen("libnvidia-ml.so.1", RTLD_NOW | RTLD_LOCAL)`, resolves `nvmlInit_v2` and `nvmlDeviceGetHandleByIndex_v2`, initializes NVML, and queries device index `0`. It then resolves optional symbols `nvmlDeviceGetUtilizationRates`, `nvmlDeviceGetPowerUsage`, and `nvmlDeviceGetTemperature`. Failure during `dlopen`, `nvmlInit_v2`, or handle lookup leaves `gpu == NULL` for the process lifetime. The library is never opened while the page is on trial or in use.

## Trial of an unlisted 580 driver

1. While the page is `PAGE_ON_TRIAL`, the `"gpu_pct"` probe advances `hardware_try_page` once per tick. All three GPU probes return empty, so `TGPU` supplies the GPU temperature.
2. Each step reads the three counters at the positions of both layouts. `fits` accepts a layout when every stamp has advanced at least twice since it was first seen or last moved backward, utilization is in `[0, 100]`, power in `[0, 1e8]` mW, temperature in `[-273.15, 1000]` °C, and the power stamp is within 5 s of the utilization stamp.
3. NVIDIA's open source does not state the unit of the driver clock. `fits` therefore scales the 5 s by the advance of the utilization stamp divided by the elapsed `CLOCK_MONOTONIC` time.
4. Exactly one fitting layout makes the page `PAGE_READY`. Two fitting layouts, or none within 10 s, make it `PAGE_REFUSED`. A step after 10 s refuses without reading the page. `unmap_page` then releases the mapping and the driver handles. Only the trial step reads the page before `PAGE_READY`, under the `selection` lock, so no probe can be reading it.

## Shared-page seqlock and freshness

1. `hardware_shared_gpu` in `src/hardware/native/gb10.c` pairs each probe with its own `struct freshness` and page counter: `"gpu_pct"` reads `perfDevUtil.info.gpuPercentBusy`, `"gpu_milliwatts"` reads `avgPowerUsage.info.averageGpuPower`, and `"gpu_celsius"` reads `temperatures[RUSD_TEMPERATURE_TYPE_GPU].temperature / 256.0` (signed 24.8 fixed-point °C), each with the `lastModifiedTimestamp` of its group.
2. `read_counter` makes up to `10` seqlock attempts. Each loads the stamp with `__ATOMIC_ACQUIRE` and retries when `before == 0` or `before >= RUSD_SEQ_START`.
3. After reading the value field, `__atomic_thread_fence(__ATOMIC_ACQUIRE)` and an `__ATOMIC_RELAXED` load of the stamp confirm that it did not change; mismatches retry. Exhausting all `10` attempts leaves `out` empty.
4. On a consistent read, `current(sensor, before)` checks `before` against `sensor->stamp` using `hardware_now()` (`CLOCK_MONOTONIC` ns). When `before != sensor->stamp`, it sets `sensor->changed = now` only if `sensor->stamp != 0 && before > sensor->stamp`, and clears `sensor->changed = 0` on first attachment (`sensor->stamp == 0`) or timestamp reversal (`before < sensor->stamp`), then updates `sensor->stamp = before`.
5. `current` returns `true` only when `sensor->changed != 0 && (now - sensor->changed) < 1500000000` (under 1.5 s on host `CLOCK_MONOTONIC`). Fresh values format into `out` with `"%.8f"`; initial, reversed, or expired counters leave `out` empty until a subsequent strictly greater driver timestamp arrives (restoring the field even when the numeric reading is unchanged).

## Dynamic NVML reads and common validation

- When the page is `PAGE_REFUSED` and `gpu != NULL`, `hardware_nvml` queries device `0` through `nvmlDeviceGetUtilizationRates` (`rates.gpu`, ignoring `rates.memory`), `nvmlDeviceGetPowerUsage` (milliwatts), or `nvmlDeviceGetTemperature(gpu, 0, &value)` (sensor `0`, °C), formatting succeeded unsigned readings with `"%u"`. Missing symbols or non-zero return codes leave only that probe empty.
- `read_gpu` in `src/hardware/nvml.blood` validates strings from either backend through `sensor_number` (`src/hardware/linux.blood`):
  - `Measurement.gpu_pct`: divisor `1.0`, valid range `[0.0, 100.0]` %.
  - `Measurement.gpu_watts`: divisor `1000.0` (milliwatts to watts), valid range `[0.0, 100000.0]` W.
  - `Measurement.gpu_celsius`: divisor `1.0`, valid range `[-273.15, 1000.0]` °C.
  - Thermal fallback: whenever `Measurement.gpu_celsius` is `.None` (unavailable GPU adapter, missing symbol, out-of-range value, or expired shared counter), `read_gpu` parses the `"TGPU"` thermal-zone probe with divisor `1000.0` and range `[-273.15, 1000.0]` °C.

## Driver line on the dashboard

- `hardware_panel` in `src/hardware/panel.blood` renders a hidden `[data-gpu-driver]` paragraph under the sensors of each Spark card and detail page. `showDriver` in `src/hardware/assets/hardware.js` fills it with `Driver <version>`, then `not yet verified` for `unverified` or `unsupported driver` for `unsupported`, then `read directly from the driver` (`shared`), `read through NVIDIA's management library` (`nvml`) or `GPU activity and power not available` (`none`), joined by ` · `.
- Live, it describes the latest report and is hidden while the Spark is offline. At a selected second it describes the report of that second. It is hidden when the report is missing or carries no `driver`, as reports from older agents do.

## Limits

- Source selection settles once per agent process; changing driver or GPU state requires restarting the agent.
- Both backends query device index `0` only (`/dev/nvidia0` or `nvmlDeviceGetHandleByIndex_v2(0, ...)`).
- Shared telemetry requires product `NVIDIA_DGX_Spark` and a listed or accepted `580.*` driver.
- A trial observes both layouts for at most `10` s, one step per tick.
- Seqlock reads retry at most `10` times per probe tick.
- Shared counters withhold the initial observation after attach, withhold after any driver timestamp reversal, and expire after `1.5` seconds (`1500000000` ns) without a timestamp change on host `CLOCK_MONOTONIC`.
- Validated output bounds: `gpu_pct` in `[0.0, 100.0]` %, `gpu_watts` in `[0.0, 100000.0]` W, and `gpu_celsius` in `[-273.15, 1000.0]` °C.

## Decisions

- [Read shared telemetry through verified DGX Spark driver layouts](../../adr/0012-spark-driver-layouts.md)
- [Isolate optional hardware probes and report shared memory once](../../adr/0004-optional-hardware-probes.md)
