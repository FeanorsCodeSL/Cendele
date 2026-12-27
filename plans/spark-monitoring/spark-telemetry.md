# Read-only telemetry on three DGX Sparks

Research verified 2026-12-27 for the [monitoring investigation](investigation.md). Which readings can Cendelë collect without counting shared resources twice, and how should we measure the cost?

## Key findings

| Scope | Candidate readings and interpretation | Sources |
|---|---|---|
| Each Spark | GB10 shares DRAM between CPU and GPU. Show one pool from `/proc/meminfo` using `MemTotal`, `MemAvailable` and separate `SwapTotal` and `SwapFree`. Available memory estimates headroom without swapping. It cannot guarantee a CUDA allocation. Missing framebuffer usage is expected. | A, B, C |
| Host pressure | Derive CPU activity from successive `/proc/stat` snapshots. Read `/proc/pressure/{cpu,memory,io}` where available. `some avg10` gives the ten-second average percentage of time with tasks stalled. `full` covers simultaneous stalls of all non-idle tasks and is undefined for system CPU. | C |
| GPU and thermals | Probe NVML for GPU busy time, temperature, power, graphics clock and clock event reasons independently. Memory utilization measures time spent reading or writing memory. Label power as GPU-reported watts. Require an explicit thermal event before reporting throttling. On Founders Edition, identify `TSOC` and `TGPU` by `/sys/class/thermal/thermal_zone*/device/path` and divide `temp` by 1,000 for °C. | A, B |
| Network | Use `rtnetlink` for Ethernet RX/TX bytes. Each ConnectX-7 QSFP port has two Ethernet interfaces with corresponding RoCE devices. Hardware-offloaded RoCE can bypass Ethernet counters. Discover `/sys/class/infiniband/*/ports/*/` and read `state` and `counters/port_{rcv,xmit}_data`. Compute each direction in bytes/s as `4 × counter delta / elapsed seconds`. Keep ports separate until mapping and overlap are verified. | D |
| Optional vLLM | One distributed deployment can have headless workers. Assign one reader per configured logical service to GET its authoritative `/metrics` once per interval. Take `vllm:num_requests_running`, `vllm:num_requests_waiting`, `vllm:kv_cache_usage_perc` (0–1) and the rate of `vllm:generation_tokens_total`. Preserve engine boundaries. Never multiply a service total by the worker count. | E |

## Constraints, options and trade-offs

Use one persistent sampler per Spark. Reuse NVML handles instead of launching a command per sample. NVIDIA recommends the stable API across driver releases. Probe `nvmlDeviceGetUtilizationRates`, `nvmlDeviceGetTemperatureV`, `nvmlDeviceGetPowerUsage` (mW), `nvmlDeviceGetClockInfo` and `nvmlDeviceGetCurrentClocksEventReasons` where present [B]. Avoid profiling, CUDA allocations and cache flushes.

Cache each reading with its time and source. Distinguish unsupported, denied, failed and stale readings from measured zero. Use monotonic intervals and withhold rates on first sample or counter reset. Bound collection time and queue size. Additional browsers should reuse the Hub snapshot.

## Open questions and hardware validation

No hardware was queried. On each Spark, verify field support and permissions under the intended account, compare GPU readings with a one-off `nvidia-smi` query, confirm port mapping and inspect the deployed vLLM metric types. Check that containers see the intended host resources.

After authorization, alternate matched runs with monitoring off and on at idle and under the same warmed inference workload. Compare the Hub running in Docker on TrueNAS with the Hub sharing a Spark. Repeat with zero and multiple viewers and a disconnected Hub. Try 1 s and 5 s sampling intervals as experiments.

Measure each agent and the Hub separately using cgroup v2 `cpu.stat` (change in `usage_usec` divided by elapsed µs gives cores), `memory.current`, `memory.peak` and `io.stat` write bytes where available [F]. Also record process RSS, telemetry bytes/s, missed samples, client tokens/s and p95 time to first token. Report paired differences and run-to-run variation against the targets in the [investigation](investigation.md#decisions-so-far).

## Sources

All sources verified 2026-12-27.

- A. NVIDIA [Spark memory guidance](https://docs.nvidia.com/dgx/dgx-spark/known-issues.html) and [thermal sensors and power](https://docs.nvidia.com/dgx/dgx-spark/hardware.html).
- B. NVIDIA [driver compatibility](https://docs.nvidia.com/deploy/nvidia-smi/), [NVML device queries](https://docs.nvidia.com/deploy/nvml-api/620/api/group__nvmlDeviceQueries.html) and [utilization semantics](https://docs.nvidia.com/deploy/nvml-api/620/api/structnvmlUtilization__t.html).
- C. Linux [process and system statistics](https://docs.kernel.org/filesystems/proc.html) and [pressure stall information](https://docs.kernel.org/accounting/psi.html).
- D. NVIDIA [Spark port mapping](https://docs.nvidia.com/dgx/dgx-spark/spark-clustering.html) and [RoCE offload](https://docs.nvidia.com/doca/sdk/rdma-over-converged-ethernet.pdf#page=3). Linux [InfiniBand counter units](https://docs.kernel.org/admin-guide/abi-stable.html) and [network statistics](https://docs.kernel.org/networking/statistics.html).
- E. vLLM [multi-node deployments](https://docs.vllm.ai/en/stable/serving/parallelism_scaling/) and [metrics](https://docs.vllm.ai/en/stable/design/metrics/).
- F. Linux [cgroup v2 resource accounting](https://docs.kernel.org/admin-guide/cgroup-v2.html).
