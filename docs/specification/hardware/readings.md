# Hardware readings
[Hardware](README.md) · [System specification](../README.md)

The [probe decision](../../adr/0004-optional-hardware-probes.md) governs these extensions to the [measurement schema](../registration/pairing.md#shared-contracts).

## Sample hardware

1. Read the single shared pool from the [common sampler](../../../src/registration/sampler.blood). Use Linux memory PSI `some avg10` for the percentage of time in the last ten seconds when one or more tasks stalled on memory.
2. Load `libnvidia-ml.so.1` dynamically. Report supported GPU utilization as percent, GPU power as watts and temperatures as degrees Celsius. Read `TSOC` independently and use `TGPU` as a GPU temperature fallback. The thermal-zone device path identifies each sensor. Missing capabilities, denial or timeouts leave affected fields absent.
3. Keep the 500 ms collection deadline and one outstanding probe per blocked source. The sampling service does not launch a management subprocess on a tick.

## Read a port

1. Identify Ethernet by interface and ifindex under `/sys/class/net` and RDMA by device and port under `/sys/class/infiniband`. Ethernet counters use bytes. Multiply the RDMA port data counter deltas by four to obtain bytes. Retain the transport and link state with the reported path.
2. Compute receive and transmit byte rates using the measured monotonic elapsed time. The first reading, an invalid interval or a decreasing counter produces no rate.
3. Format rates in MiB/s on the [hardware panel](../../../src/hardware/panel.blood). A nonzero rate too small to display at two decimals shows below 0.01 MiB/s. Show each path separately. Never add link-layer views of the same traffic.

The [overview](../overview/timeline.md) summarizes a single busy port. The full network list and memory history are available in the expandable section on the overview and directly on the Spark detail page.
