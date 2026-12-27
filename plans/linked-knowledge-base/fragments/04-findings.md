# T04 findings fragment — Hardware

## Code defects

Zero product code defects were found in `src/hardware/**`. Every runtime behavior documented in `docs/specification/hardware/{README.md,readings.md,gpu.md,network.md}` was verified directly against `src/hardware/{package.blood,feature.json,hardware.ffi,linux.blood,nvml.blood,network.blood,panel.blood}`, `src/hardware/assets/{hardware.js,hardware.css}`, `src/hardware/native/{hardware.h,hardware.c,linux.c,gb10.c,nvml.c}`, `deploy/hub/Dockerfile`, and `scripts/build.py`.

## Test-coverage gaps

### Shared GB10 GPU fixture uses a single shared timestamp across all three counters

- **Location:** `tests/support/hardware.py:105-118` (`Sensors.gpu_sample`), `tests/cases/HOST-01.py:25-49` (`Hardware.test_shared_gpu_counters_require_fresh_valid_data_and_recover`), covering `src/hardware/native/gb10.c:98-136`.
- **Gap:** `Sensors.gpu_sample` writes the same `timestamp` to all three `RM_USER_SHARED_DATA` counter offsets (`1976` busy, `2296` temperature, `2424` watts) in one loop. Consequently, no automated test proves:
  1. Independent per-counter expiry in `hardware_shared_gpu` (freezing one counter's `lastModifiedTimestamp` past 1.5 s while the other two counters continue advancing).
  2. Timestamp reversal (`stamp < sensor->stamp`) in `current()` resetting `sensor->changed = 0` and requiring a subsequent strictly increasing timestamp.
  3. Restoring an expired shared counter via a newer timestamp when the numeric reading itself is unchanged.
  4. Seqlock retry behavior when `before >= RUSD_SEQ_START` or when `stamp` changes mid-read.
- **Documentation action taken:** `docs/specification/hardware/gpu.md` documents the per-sensor `struct freshness` implementation as written in `src/hardware/native/gb10.c`, while `docs/specification/hardware/README.md` (`## Outcomes to preserve`) and `docs/specification/hardware/stories/readings.md` (`AC5`) restrict their proved claims to what `Hardware.test_shared_gpu_counters_require_fresh_valid_data_and_recover` actually verifies.
