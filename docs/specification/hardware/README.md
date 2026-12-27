# Hardware
[System specification](../README.md)

## What it owns

Optional GPU, pressure, temperature and network collectors and their per-Spark presentation.

## How it behaves

Each sensor contributes only a valid observation. The agent reports available system memory from the common sampler and enriches it with independent GPU, pressure and link data. A compatible Spark reads GPU counters from the driver’s shared page. Other installations use the NVIDIA Management Library (NVML).

## Where to change it

Use `linux.blood` for Linux counters, `nvml.blood` for NVIDIA measurements, `network.blood` for link data and `panel.blood` for presentation. Native calls are isolated in `src/hardware/native/`.

## Source and verification

[Source](../../../src/hardware/package.blood) · [Product contract](stories/readings.md) · [Verification playbook](../../agents/verify.md)

## Outcomes to preserve

A delayed or inaccessible sensor cannot hide other data. Frozen shared counters expire independently. GPU power is labeled separately from system power. Shared RAM is counted once. Ethernet and RDMA remain separate even when they refer to one physical link.

## Surface

| Entry | Result |
|---|---|
| Agent Collector hooks | Extend `Measurement` with hardware and port observations |
| Overview and Spark detail | Display each available sensor, unit and port |
| NVIDIA shared telemetry or `libnvidia-ml.so.1` | Read supported device fields without starting a command per sample |

## Architectural decisions

- [Isolate optional hardware probes and report shared memory once](../../adr/0004-optional-hardware-probes.md)
- [Read shared telemetry on a matching DGX Spark driver](../../adr/0011-spark-driver-telemetry.md)

## Topics

- [Hardware readings](readings.md)
- [GPU telemetry source selection](gpu.md): DGX Spark shared-driver telemetry, freshness checks, and NVML fallback.
- [Network port rates and display](network.md): Ethernet and RDMA sysfs counters, rate derivation, and hardware panel display.
- [Product contract](stories/readings.md)
