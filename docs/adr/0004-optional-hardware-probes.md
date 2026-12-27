# Isolate optional hardware probes and report shared memory once

GB10 shares memory between processors and exposes driver-dependent management fields. Adding GPU allocations to host memory or adding overlapping Ethernet and RDMA paths would misstate resource use. Read the system pool once and query each supported sensor independently using the [available GPU source](0011-spark-driver-telemetry.md). Bound collection work so an unavailable device cannot block the report cadence. Running an external management program on every tick would require repeated process startup and driver initialization.

Governs [Hardware](../specification/hardware/README.md), [Hardware readings](../specification/hardware/readings.md) and [Linux sampling](../../src/hardware/linux.blood), [GPU measurements](../../src/hardware/nvml.blood) and [link rates](../../src/hardware/network.blood).
