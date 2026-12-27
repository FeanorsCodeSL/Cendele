# GPU telemetry source selection
[Hardware](README.md) · [System specification](../README.md)

Read this for DGX Spark shared-driver GPU telemetry (`RM_USER_SHARED_DATA`), host-monotonic freshness expiry, dynamic NVML fallback, and GPU unit and range validation (`src/hardware/native/gb10.c`, `src/hardware/native/nvml.c`, `src/hardware/nvml.blood`). Probe scheduling and `TGPU` thermal-zone reading live in [Hardware readings](readings.md).

## Build-time driver headers

- Stage `driver-headers` in `deploy/hub/Dockerfile` downloads NVIDIA `open-gpu-kernel-modules` tag `580.196.07` (SHA-256 verified), extracts `src/common/sdk/nvidia/inc`, `src/common/inc`, `src/nvidia/arch/nvalloc/unix/include`, and `COPYING` to `/driver`, and generates `/driver/driver_version.h` defining `#define CENDELE_DRIVER_VERSION "580.196.07"`.
- When staging the `agent` role with `/driver/driver_version.h` present, `scripts/build.py` adds `-DCENDELE_GB10` and appends the four `/driver` include directories; separately, whenever `/transport` exists during `agent` staging, `scripts/build.py` exports `/driver/COPYING` to `/out/nvidia-COPYING`. Passing `--testing` also adds `-DCENDELE_TESTING`. Without `-DCENDELE_GB10`, `src/hardware/native/gb10.c` compiles stub `hardware_open_shared_gpu` (returning `false`) and no-op `hardware_shared_gpu`.

## Source selection flow

1. All three GPU probe threads (`"gpu_pct"`, `"gpu_milliwatts"`, `"gpu_celsius"`) enter `hardware_nvml` in `src/hardware/native/nvml.c`, which executes `open_gpu()` once for the process lifetime through `pthread_once(&setup, open_gpu)`.
2. `open_gpu()` invokes `hardware_open_shared_gpu()` in `src/hardware/native/gb10.c`. When it returns `true`, `shared` becomes `true` and `libnvidia-ml.so.1` is never opened.
3. Under `#ifdef CENDELE_TESTING`, `hardware_open_shared_gpu()` first opens `/sys/class/gb10` (`O_RDONLY | O_CLOEXEC`). When that file exists, it verifies `fstat().st_size == sizeof(NV00DE_SHARED_DATA)` (`2608` bytes), maps it read-only (`mmap(..., PROT_READ, MAP_SHARED, fd, 0)`), closes `fd`, and returns the mapping result directly without opening `/dev/nvidia*`.
4. When no testing fixture exists, `hardware_open_shared_gpu()` requires exact matches on `/sys/class/dmi/id/product_name` (`"NVIDIA_DGX_Spark"`) and `/sys/module/nvidia/version` (`CENDELE_DRIVER_VERSION` = `"580.196.07"`, 64-byte read with optional single trailing `\n` stripped).
5. On a match, it opens `/dev/nvidiactl` (`ctl`), `/dev/nvidia0` (`gpu`), and a second `/dev/nvidiactl` (`view`) with `O_RDWR | O_CLOEXEC`. `map_counters` registers `ctl` on `gpu` (`NV_ESC_REGISTER_FD`), allocates `NV01_ROOT_CLIENT` → `NV01_DEVICE_0` → `NV20_SUBDEVICE_0` → `RM_USER_SHARED_DATA` via `NV_ESC_RM_ALLOC` with `polledDataMask = NV00DE_RUSD_POLL_PERF | NV00DE_RUSD_POLL_POWER | NV00DE_RUSD_POLL_THERMAL`, maps the shared object onto `view` via `NV_ESC_RM_MAP_MEMORY` (`NVOS33_FLAGS_ACCESS_READ_ONLY`, length `sizeof *page`), and `read_only_view` maps `view` via `mmap(..., PROT_READ, MAP_SHARED, view, 0)`. `view` is closed; `ctl` and `gpu` remain open while mapped and are closed on failure.
6. If `hardware_open_shared_gpu()` returns `false`, `open_gpu()` calls `dlopen("libnvidia-ml.so.1", RTLD_NOW | RTLD_LOCAL)`, resolves `nvmlInit_v2` and `nvmlDeviceGetHandleByIndex_v2`, initializes NVML, and queries device index `0`. It then resolves optional symbols `nvmlDeviceGetUtilizationRates`, `nvmlDeviceGetPowerUsage`, and `nvmlDeviceGetTemperature`. Failure during `dlopen`, `nvmlInit_v2`, or handle lookup leaves `gpu == NULL` for the process lifetime.

## Shared-page seqlock and freshness

1. `hardware_shared_gpu` in `src/hardware/native/gb10.c` pairs each probe with its own static `struct freshness` (`utilization`, `power`, `heat`) and shared-page counter:
   - `"gpu_pct"` → `page->perfDevUtil.lastModifiedTimestamp`, value `page->perfDevUtil.info.gpuPercentBusy`
   - `"gpu_milliwatts"` → `page->avgPowerUsage.lastModifiedTimestamp`, value `page->avgPowerUsage.info.averageGpuPower`
   - `"gpu_celsius"` → `page->temperatures[RUSD_TEMPERATURE_TYPE_GPU].lastModifiedTimestamp`, value `page->temperatures[RUSD_TEMPERATURE_TYPE_GPU].temperature / 256.0` (signed 24.8 fixed-point °C)
2. Up to `10` seqlock attempts load `stamp` with `__ATOMIC_ACQUIRE`, retrying when `before == 0` or `before >= RUSD_SEQ_START`.
3. After reading the value field, `__atomic_thread_fence(__ATOMIC_ACQUIRE)` and an `__ATOMIC_RELAXED` load of `stamp` confirm `before == reloaded`; mismatches retry. Exhausting all `10` attempts leaves `out` empty.
4. On a consistent read, `current(sensor, before)` checks `before` against `sensor->stamp` using `hardware_now()` (`CLOCK_MONOTONIC` ns). When `before != sensor->stamp`, it sets `sensor->changed = now` only if `sensor->stamp != 0 && before > sensor->stamp`, and clears `sensor->changed = 0` on first attachment (`sensor->stamp == 0`) or timestamp reversal (`before < sensor->stamp`), then updates `sensor->stamp = before`.
5. `current` returns `true` only when `sensor->changed != 0 && (now - sensor->changed) < 1500000000` (under 1.5 s on host `CLOCK_MONOTONIC`). Fresh values format into `out` with `"%.8f"`; initial, reversed, or expired counters leave `out` empty until a subsequent strictly greater driver timestamp arrives (restoring the field even when the numeric reading is unchanged).

## Dynamic NVML reads and common validation

- When `shared` is `false` and `gpu != NULL`, `hardware_nvml` queries device `0` through `nvmlDeviceGetUtilizationRates` (`rates.gpu`, ignoring `rates.memory`), `nvmlDeviceGetPowerUsage` (milliwatts), or `nvmlDeviceGetTemperature(gpu, 0, &value)` (sensor `0`, °C), formatting succeeded unsigned readings with `"%u"`. Missing symbols or non-zero return codes leave only that probe empty.
- `read_gpu` in `src/hardware/nvml.blood` validates strings from either backend through `sensor_number` (`src/hardware/linux.blood`):
  - `Measurement.gpu_pct`: divisor `1.0`, valid range `[0.0, 100.0]` %.
  - `Measurement.gpu_watts`: divisor `1000.0` (milliwatts to watts), valid range `[0.0, 100000.0]` W.
  - `Measurement.gpu_celsius`: divisor `1.0`, valid range `[-273.15, 1000.0]` °C.
  - Thermal fallback: whenever `Measurement.gpu_celsius` is `.None` (unavailable GPU adapter, missing symbol, out-of-range value, or expired shared counter), `read_gpu` parses the `"TGPU"` thermal-zone probe with divisor `1000.0` and range `[-273.15, 1000.0]` °C.

## Limits

- Source selection runs once per agent process via `pthread_once`; changing driver or GPU state requires restarting the agent.
- Both backends query device index `0` only (`/dev/nvidia0` or `nvmlDeviceGetHandleByIndex_v2(0, ...)`).
- Shared telemetry requires exact matches on `/sys/class/dmi/id/product_name` (`"NVIDIA_DGX_Spark"`) and `/sys/module/nvidia/version` (`"580.196.07"`), or `/sys/class/gb10` of exactly `2608` bytes under `-DCENDELE_TESTING`.
- Seqlock reads retry at most `10` times per probe tick.
- Shared counters withhold the initial observation after attach, withhold after any driver timestamp reversal, and expire after `1.5` seconds (`1500000000` ns) without a timestamp change on host `CLOCK_MONOTONIC`.
- Validated output bounds: `gpu_pct` in `[0.0, 100.0]` %, `gpu_watts` in `[0.0, 100000.0]` W, and `gpu_celsius` in `[-273.15, 1000.0]` °C.

## Decisions

- [Read shared telemetry on a matching DGX Spark driver](../../adr/0011-spark-driver-telemetry.md)
- [Isolate optional hardware probes and report shared memory once](../../adr/0004-optional-hardware-probes.md)
