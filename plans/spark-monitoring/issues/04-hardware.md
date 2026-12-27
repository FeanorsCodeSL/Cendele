# T4 — Read each Spark’s hardware without double-counting memory

Status: Integrated

Branch: t4-hardware

Worktree: .worktrees/t4-hardware

Session: spark-monitoring

Add independent GPU, temperature, memory pressure and network collectors. Render live hardware cards and a Spark detail panel from the shared snapshot. Keep the existing available-memory reader as the only source of that field. Use the same keys with or without the history provider.

- Mapped User Stories — HOST-01
- Blocked by: T2
- Own `src/hardware/package.blood`, `src/hardware/linux.blood`, `src/hardware/nvml.blood`, `src/hardware/network.blood`, `src/hardware/panel.blood`, `src/hardware/native/**`, `src/hardware/assets/**`, `tests/cases/HOST-01.py` and `tests/live/HOST-01.py`.
- Contract — Register `Collector` and `Panel` implementations for GPU activity, GPU watts, GPU and system °C, total unified bytes, stall percentage, Ethernet bytes/s and RDMA link state and per-direction bytes/s. Read named sensors, isolate unavailable capabilities and retain per-port provenance. No CUDA allocation or per-tick shell process.

## Verification

- HOST-01 Gate 1 — `python scripts/check.py HOST-01`. Compare known counters with displayed values and units. Count shared memory once. After a network counter reset show a gap. With an unavailable GPU library or denied sensor keep every unaffected reading visible. Never add overlapping network paths. Check a first sample, a slow sensor and the GPU-only power label.
- HOST-01 Gate 2 — `python scripts/live.py HOST-01`. Open each machine and compare the readings with independent system readings taken at the same time. Save a side-by-side table, including an unavailable field. Use the actual three GB10 hosts for the hardware claim.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](../delivery.md#verification-contract) and attach the observations to the ticket.

## Documents to update

- `docs/specification/hardware/README.md` and `docs/specification/hardware/readings.md` for the behavior and public surface above.
- `docs/specification/hardware/stories/readings.md` for HOST-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0004-optional-hardware-probes.md` and `docs/adr/README.md` for the hardware decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for hardware and `src/hardware/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for HOST-01.
- `GLOSSARY.md` (unified memory and memory pressure).

## Integration evidence

On 921ad46, python scripts/check.py HOST-01 passed all four public cases after integration. The task branch passed the same checks, python scripts/docs/check_knowledge_base.py and python scripts/live.py HOST-01. See .artifacts/HOST-01/ for 39 local comparisons, including controlled sensor inputs. Physical GB10, NVML and RDMA checks remain open.

[Integration proof and pending physical checks](../proof.md)
