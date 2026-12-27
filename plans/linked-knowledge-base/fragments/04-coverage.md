# T04 coverage fragment — Hardware

Maps every passage from the prior Hardware documentation (`docs/specification/hardware/{README.md,readings.md,stories/readings.md}`, `docs/adr/0004-optional-hardware-probes.md`, and `docs/adr/0011-spark-driver-telemetry.md`) to its disposition.

## Prior `docs/specification/hardware/README.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| `What it owns` ("Optional GPU, pressure, temperature and network collectors and their per-Spark presentation.") | moved | Expanded in `docs/specification/hardware/README.md` (`## What it owns`). |
| `How it behaves` (independent valid observations, available memory from common sampler, shared GPU page vs NVML) | moved | Expanded to include both `memory_total` and `memory_available` and linked to `readings.md`, `gpu.md`, and `network.md` in `docs/specification/hardware/README.md` (`## How it behaves`). |
| `Where to change it` prose (`linux.blood`, `nvml.blood`, `network.blood`, `panel.blood`, `src/hardware/native/`) | moved | Replaced with `| Change | Start in |` table naming all `src/hardware/` files including `package.blood`, `feature.json`, `hardware.ffi`, `assets/hardware.js`, `assets/hardware.css`, and every file under `src/hardware/native/`. |
| `Source and verification` inline links | moved | Replaced with `| Behavior | Implementation | Tests |` table plus links to `stories/readings.md` and `../../agents/verify.md`. |
| `Outcomes to preserve`: delayed/inaccessible sensor isolation, GPU-only power label, shared RAM counted once, Ethernet/RDMA separation | moved | Replaced with `| Outcome | How to check it | Proving test |` rows citing exact tests in `hardware_tests.blood`, `tests/cases/HOST-01.py`, and `tests/live/HOST-01.py`. |
| `Outcomes to preserve`: "Frozen shared counters expire independently." | dropped | Exceeded test proof because `tests/support/hardware.py:105-118` writes one shared timestamp to all three counters; per-sensor implementation moved to `gpu.md`, proved shared-expiry behavior narrowed in `README.md` and `stories/readings.md`, and test gap logged in `04-findings.md`. |
| `Surface` 2-column table (`Agent Collector hooks`, `Overview and Spark detail`, `NVIDIA shared telemetry or libnvidia-ml.so.1`) | linked / dropped | Hardware has no standalone external entry point; `## Surface` now links `../access/README.md`, `../registration/README.md`, and `../overview/README.md`. Internal hooks belong in `../registration/contracts.md` and `## Where to change it`; GPU backends moved to `gpu.md`. |
| `Architectural decisions` (`0004`, `0011`) | moved | Preserved in `docs/specification/hardware/README.md` (`## Architectural decisions`). |
| `Topics` listing `[Product contract](stories/readings.md)` | dropped | Product contracts belong in `docs/specification/stories.md`, not under `## Topics` (standard rule); referenced under `## Source and verification`. |

## Prior `docs/specification/hardware/readings.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| Opening sentence linking ADR `0004` and `../registration/contracts.md` | moved | Replaced with scope-first opening paragraph in `readings.md`; ADR `0004` placed under `## Decision`. |
| `## Sample hardware` step 1 (shared pool from `sampler.blood`, Linux PSI `some avg10`) | moved | `docs/specification/hardware/readings.md` (`## Unified memory and probe pool`, `## Linux PSI and thermal probes`), linking `../registration/reporting.md`. |
| `## Sample hardware` step 2 (GPU source selection, GPU metrics, `TSOC` and `TGPU` thermal zones, isolation) | moved | Split cleanly: `TSOC`/`TGPU` ACPI `device/path` scanning and isolation in `readings.md`; GPU source selection, metrics, and `TGPU` fallback in `gpu.md`. |
| `## Sample hardware` step 3 (500 ms deadline, one outstanding probe per blocked source, no subprocess per tick) | moved | `docs/specification/hardware/readings.md` (`## Flow`, `## Limits`). |
| `## Read the GPU` (both paragraphs: GB10 product/version match, `RM_USER_SHARED_DATA`, NVML fallback, seqlock, timestamp advance, 1.5 s monotonic expiry, recovery, 24.8 fixed-point, `nvml.blood` checks) | moved | `docs/specification/hardware/gpu.md` (with timestamp-advance and 1.5 s expiry rationale folded into `docs/adr/0011-spark-driver-telemetry.md`). |
| `## Read a port` step 1 (Ethernet `/sys/class/net` with `ifindex`, RDMA `/sys/class/infiniband` x4 bytes) | moved | `docs/specification/hardware/network.md` (`## Counter sampling and rate derivation`). |
| `## Read a port` step 1 ("Retain the transport and link state with the reported path" implied for Ethernet) | dropped | Contradicted code (`src/hardware/native/linux.c:55-62` sets `state[0] = 0` for Ethernet; `src/hardware/network.blood:44-49` sets `link` only on RDMA); corrected in `network.md`. |
| `## Read a port` step 2 (monotonic elapsed rates; first reading, invalid interval, decreasing counter yield no rate) | moved | `docs/specification/hardware/network.md` (`## Counter sampling and rate derivation`, `## Limits`). |
| `## Read a port` step 3 (MiB/s formatting attributed to `panel.blood`, `<0.01 MiB/s`, separate paths) | moved | Corrected and moved to `docs/specification/hardware/network.md` (`## Hardware panel rendering`), linking `../registration/contracts.md` for `window.cendele.seriesValue`. |
| Closing paragraph describing overview single busy port and expandable section | linked | Replaced duplicated overview layout prose with a link to `../overview/timeline.md` in `docs/specification/hardware/network.md`. |

## Prior `docs/specification/hardware/stories/readings.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| `[Capability](../README.md)` breadcrumb | moved | Replaced with standard `[Hardware](../README.md) · [User stories](../../stories.md)` breadcrumb and scope sentence. |
| `HOST-01` story and three legacy bullets | moved | Reformatted to `**Story.**` and plain-language `- **AC1:**` through `- **AC6:**` matching all proved `HOST-01` behaviors. |
| Legacy `Story \| Automated \| Live` table | moved | Replaced with per-criterion `| Story | Criterion | Test |` `## Test contract` naming exact Blood, unittest, and live tests. |

## Prior ADRs `0004` and `0011`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| `docs/adr/0004-optional-hardware-probes.md` body and `Governs` | moved | Retained single-paragraph form, folded in ACPI `device/path` thermal suffix rationale, and expanded `Governs` to include `network.md`, `panel.blood`, `assets/hardware.js`, and `native/{hardware.c,hardware.h,linux.c,nvml.c}`. |
| `docs/adr/0011-spark-driver-telemetry.md` body and `Governs` | moved | Retained single-paragraph form, folded in timestamp-advance and 1.5 s monotonic expiry rationale, replaced `readings.md#read-the-gpu` with `gpu.md`, and added `native/nvml.c` and `scripts/build.py` to `Governs`. |
