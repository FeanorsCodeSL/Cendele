# Hardware readings
[Hardware](README.md) · [System specification](../README.md)

The [probe decision](../../adr/0004-optional-hardware-probes.md) governs these extensions to the [measurement schema](../registration/pairing.md#shared-contracts).

## Sample hardware

1. Read the single shared pool from the [common sampler](../../../src/registration/sampler.blood). Use Linux memory PSI `some avg10` for the percentage of time in the last ten seconds when one or more tasks stalled on memory.
2. Select the [GPU source](#read-the-gpu) once. Report supported GPU utilization as percent, GPU power as watts and temperatures as degrees Celsius. Read `TSOC` independently and use `TGPU` as a GPU temperature fallback. The thermal-zone device path identifies each sensor. Missing capabilities, denial or timeouts leave affected fields absent.
3. Keep the 500 ms collection deadline and one outstanding probe per blocked source. The sampling service does not launch a management subprocess on a tick.

## Read the GPU

The [Spark adapter](../../../src/hardware/native/gb10.c) checks the product name and exact kernel driver version against the [pinned headers](../../../deploy/hub/Dockerfile). It requests performance, power and thermal updates for device 0 using the non-privileged NVIDIA `RM_USER_SHARED_DATA` interface and maps the page read-only. A missing match or failed setup selects the [dynamic NVML adapter](../../../src/hardware/native/nvml.c) for the process lifetime.

Read each field between matching valid driver timestamps. Require a timestamp advance after attachment and after a clock reversal. Compare elapsed time on the host’s monotonic clock because the driver clock has a separate origin. Suppress a value after 1.5 seconds without a change to its timestamp. A later update restores the field even when the value itself is unchanged. Read GPU busy percent, average GPU power in milliwatts and GPU temperature in signed 24.8 fixed point. Convert the temperature to degrees and pass the values through the common [unit and range checks](../../../src/hardware/nvml.blood).

## Read a port

1. Identify Ethernet by interface and ifindex under `/sys/class/net` and RDMA by device and port under `/sys/class/infiniband`. Ethernet counters use bytes. Multiply the RDMA port data counter deltas by four to obtain bytes. Retain the transport and link state with the reported path.
2. Compute receive and transmit byte rates using the measured monotonic elapsed time. The first reading, an invalid interval or a decreasing counter produces no rate.
3. Format rates in MiB/s on the [hardware panel](../../../src/hardware/panel.blood). A nonzero rate too small to display at two decimals shows below 0.01 MiB/s. Show each path separately. Never add link-layer views of the same traffic.

The [overview](../overview/timeline.md) summarizes a single busy port. The full network list and memory history are available in the expandable section on the overview and directly on the Spark detail page.
