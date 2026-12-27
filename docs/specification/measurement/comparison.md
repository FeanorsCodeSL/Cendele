# Compare trial records
[Measurement](README.md) · [System specification](../README.md)

Run `cendele measure compare --input trials.json --output report.json` with a local input file and a new output path. See the [operator protocol](../../../tests/hardware/protocol.md) for collection and measurement definitions. The CLI has no network or Hub dependency.

## Input

Supply a regular file of at most 4 MiB containing a JSON array in acquisition order. Use 1–512 trials, at most 64 cost entries per trial and trimmed, nonempty string labels of at most 256 UTF-8 bytes without control characters. Supply one object per trial. Use JSON numbers in the units below and `null` for unknown measurements. Use nonnegative readings, whole numbers for counts and byte deltas, and at least one microsecond of elapsed time. The CLI rejects floating-point readings above 10¹⁵. Never write a credential, raw request or prompt to this file.

| Fields | Meaning |
|---|---|
| `placement` | `truenas` or `spark` |
| `scenario` | `idle-0`, `idle-2`, `steady-0`, `steady-2`, `outage-0` or `outage-2`. The suffix is the monitored tab count. Use `empty_hub` separately. |
| `pair`, `order`, `enabled` | Nonempty pair identifier within placement and scenario, integer 1 or 2 for execution order, and a Boolean recording whether monitoring ran. Keep both halves together in execution order within their group. Alternate which half goes first across consecutive pairs. |
| `hardware`, `model`, `workload`, `prompt_mix`, `warmup` | Stable, nonempty string identifiers for the controlled conditions. Include versions and the measurement method in the workload identity. |
| `elapsed_s`, `samples`, `missed` | Wall seconds, independent sample count, expected observations missing across the trial. A disabled agent has no expected observations. Supply zero missed observations in the baseline. |
| `requests`, `generation_tps`, `first_token_ms` | Independent completed request count, generated tokens per second and first-token p95 in milliseconds. Use at least 20 requests for inference. For idle and empty trials use zero requests, zero or unknown generation and unknown latency. |
| `costs` | Array of resource observations defined below. Keep the same host scope across both halves of a pair. Preserve names within each role across repetitions and the hardware identifier on the empty Hub trial. |

Each observation has a `kind`, a stable `name`, peak and steady resident memory in MiB (`peak_mib`, `steady_mib`), user plus system CPU seconds (`cpu_s`) and interval byte deltas (`rx_bytes`, `tx_bytes`, `written_bytes`). Use the corresponding container or machine measure for aggregate scopes. Include each host once in both halves. Include the TrueNAS host when it provides the Hub.

| Scope | Required observations |
|---|---|
| Disabled | At least three distinct `host` totals on the Spark placement and four for TrueNAS. |
| Enabled | Same hosts, three distinct `agent` entries, one `hub`, at least one `container` and the `browser` cost for two-tab scenarios. |
| Empty Hub | Separate enabled trial with order 1, an independent ID, one `empty_hub` and at least one `container` on each placement. |

## Read the report

The JSON `trials` list retains the inputs, reasons and calculated resource readings, including `rx_bps` and `tx_bps` in bytes per second. A value at or above the limit is a miss. For each agent, `rss` uses peak resident memory against 10 MiB, `cpu` uses the share of one core against 0.5%, and `wire` uses combined receive and transmit against 5 KiB/s. The `empty_hub` peak limit is 30 MiB. Check the peak alongside the steady reading to spot transient costs. Account for an unavailable field separately from a zero.

The `groups` list compares repetitions within one placement and scenario. The `baseline` and `monitored` indices start at zero in the trial list. A missing half has a null index. Subtract the disabled value from the enabled value in each pair. A negative generation change or positive latency change signals possible impact. Inspect the individual results and their minimum, maximum and mean. Review reasons for incomplete evidence. A matched result describes comparable trials only. It cannot certify trial provenance or prove a negligible impact. Missing scenarios require separate collection.
