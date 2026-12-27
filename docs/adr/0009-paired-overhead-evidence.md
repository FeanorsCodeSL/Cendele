# Compare inference with matched monitoring trials

A small monitoring process can still contend with inference for CPU time, memory bandwidth or network capacity. Pair measurements of the same workload with monitoring off and on. Alternate run order to reduce drift. Keep each location, scenario and workload separate. Require at least three comparable pairs and expose the spread and any incomplete evidence. Measure each agent independently so one costly process cannot disappear in an average. Use the independent workload driver for both runs. The dashboard cannot supply the baseline while it is off.

An offline command keeps measurement tools out of the one-second collection loop. Its input and report belong to the operator, outside the Hub data volume.

Governs [Measurement](../specification/measurement/README.md), [Compare trial records](../specification/measurement/comparison.md) and the [trial protocol](../../tests/hardware/protocol.md).
