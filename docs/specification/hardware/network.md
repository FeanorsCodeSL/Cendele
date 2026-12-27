# Network port rates and display
[Hardware](README.md) · [System specification](../README.md)

Read this for Ethernet and RDMA sysfs counter sampling, monotonic byte-rate derivation, and per-Spark hardware panel rendering (`src/hardware/native/linux.c`, `src/hardware/network.blood`, `src/hardware/panel.blood`, `src/hardware/assets/hardware.js`, `src/hardware/assets/hardware.css`). Numeric unit formatting via `window.cendele.seriesValue` lives in [Shared wire, hook, and browser contracts](../registration/contracts.md), per-series freshness thresholds live in [Contact and sensor freshness](../history/freshness.md), and overview disclosure and single-port summary layout live in [Compare a selected second](../overview/timeline.md).

## Counter sampling and rate derivation

1. On each tick, the `"ethernet"` and `"rdma"` probes run `hardware_ethernet` and `hardware_rdma` in `src/hardware/native/linux.c`, appending tab-separated records (`<port>\t<index>\t<monotonic_ns>\t<rx>\t<tx>\t<state>\n`) into their `8192`-byte probe buffers while at least `256` bytes of headroom remain.
2. `hardware_ethernet` scans `/sys/class/net/<iface>`, validating `<iface>` with `valid_name` (not starting with `.`, length `<= 64`, ASCII alphanumerics plus `-_.:`). `read_port(..., false)` requires `<iface>/type` equal to `"1"` (`ARPHRD_ETHER`, excluding loopback `772` and non-Ethernet types) and readable `<iface>/ifindex`, reads `statistics/rx_bytes` and `statistics/tx_bytes` independently, and always sets `state[0] = 0` so Ethernet emits no `link` state.
3. `hardware_rdma` scans `/sys/class/infiniband/<dev>/ports/<num>`, validating `<dev>` with `valid_name` and `<num>` as ASCII digits only, and builds `<dev>:<num>` in a `65`-byte buffer (`<= 64` chars). `read_port(..., true)` sets `index = "-"`, reads `state` (`64`-byte buffer), and reads `counters/port_rcv_data` and `counters/port_xmit_data` independently.
4. `read_port` drops any port whose `index`, `rx`, `tx`, or `state` contains `\n`, `\r`, or `\t`, timestamps the line with `hardware_now()` (`CLOCK_MONOTONIC` ns), and drops any line that does not fit in the remaining buffer.
5. `collect_hardware` in `src/hardware/linux.blood` calls `append_paths` in `src/hardware/network.blood` for `"rdma"` first and `"ethernet"` second, passing both the prior tick's buffer (`previous = true`) and the current tick's buffer (`previous = false`).
6. `append_paths` indexes 6-field lines from `previous` by `"<port>/<index>"` into `PortCounters { time_ns, rx, tx }`. For each 6-field line in `current` while `paths.len() < 32`, it validates `fields[0]` with `safe_label(..., "-_.:", 64)`, creates `NetworkPath { transport, port }`, and applies transport rules:
   - `"rdma"`: multiplies counter deltas by `4.0` (4-byte InfiniBand/RoCE data units) and parses `link` via `rdma_link(fields[5])`, splitting on the first `:`, trimming whitespace, and keeping the result only if it satisfies `safe_label(..., "-_ ", 32)`.
   - `"ethernet"`: multiplies counter deltas by `1.0` and leaves `link` as `.None`.
7. When `"<port>/<index>"` matches a prior entry with `prior.time_ns > 0` and `after.time_ns > prior.time_ns`, `byte_rate` computes `rx_bps` and `tx_bps` independently as `(last - first) * scale * 1e9 / (after.time_ns - prior.time_ns)`. A first sample, replaced Ethernet `ifindex` (key mismatch), missing counter in one direction, decreasing counter (`last < first`), non-advancing clock, or rate above `1.0e15` B/s yields `.None` for the affected direction(s) while preserving unaffected directions and paths. A zero delta yields `Some(0.0)`. Overlapping Ethernet and RDMA paths are never summed.

## Hardware panel rendering

1. `hardware_panel(detail)` in `src/hardware/panel.blood` (wired into `overview_panels` with `detail = false` and `detail_panels` with `detail = true` via `src/hardware/feature.json`) emits `/assets/hardware.css`, `/assets/hardware.js`, `<template id="hardware-card">`, and `<template id="hardware-port">`.
2. `<template id="hardware-card">` renders six `[data-hardware-field]` rows (`Unified memory total`, `Memory stalls · 10 s`, `GPU activity`, `GPU-reported power`, `GPU temperature`, `System temperature`, initially `"Unavailable"`) and `<div data-network></div>`. When `detail` is `true`, it adds explanatory text for the shared CPU/GPU memory pool, ten-second stalls, and separate Ethernet/RDMA comparison. Available memory (`[data-memory]`) is rendered by `src/registration/roster.blood`.
3. On load, `src/hardware/assets/hardware.js` clones `#hardware-card` into every `article[data-agent]` card and re-renders on `cendele:history`, `cendele:selection`, and `cendele:snapshot` (when `window.cendele.history` is absent). Overview's script controls disclosure placement and collapsed port summaries (see [Compare a selected second](../overview/timeline.md)).
4. In `render()`, live mode (`history?.selected == null`) reads `agent.latest`, treats `agent.status === "offline"` as `"Offline"`, and treats `agent.age_ms >= 1000` as `"Gap"`. Selected-second mode reads `history.point(agent.id, selected)?.observation` and treats a missing point as `"Gap"`. Without an observation in live mode, fallback text is `"Awaiting data"`; otherwise `"Unavailable"`.
5. `reading(field, value, age, unavailable)` returns `"Stale · " + Math.floor(age / 1000) + " s"` and sets `data-stale` whenever `age >= 3000` ms in live online mode (`freshness` is empty while offline or viewing history). When `value == null`, it returns `unavailable` if `age == null` and `"Gap"` if `age != null`. Otherwise it displays `link` verbatim and formats every numeric field with `window.cendele.seriesValue(field, value)` ([Shared wire, hook, and browser contracts](../registration/contracts.md)), rendering `rx_bps` and `tx_bps` in `MiB/s` with `<0.01 MiB/s` for nonzero rates below `0.005 MiB/s`.
6. `showPorts` merges ports from `measurements.network` with `freshness` keys matching `network/<transport>/<port>/<field>`, sorts port IDs (`<transport>/<port>`) using `new Intl.Collator(undefined, {numeric: true})`, labels headings `"RDMA "` or `"Ethernet "`, removes `[data-network-field="link"]` from Ethernet rows, uses `"Gap"` as the missing fallback for `rx_bps` and `tx_bps`, and writes `missing` into `[data-network]` when no ports exist. `src/hardware/assets/hardware.css` styles `[data-stale]` with `var(--warn)`, dims `.hardware` under `[data-connection="disconnected"]`, and lays out `.spark-detail` sensors and ports in a responsive grid.

## Limits

- At most `32` `NetworkPath` entries per observation (`append_paths` cap matching `valid_network` in `src/registration/contracts.blood`), filled with `"rdma"` ports before `"ethernet"` interfaces.
- Probe buffers hold `8192` bytes per transport; `hardware_ethernet` and `hardware_rdma` stop appending once fewer than `256` bytes remain.
- Port names (`<iface>` or `<dev>:<num>`) are at most `64` characters matching ASCII alphanumerics plus `-_.:` (not starting with `.`).
- RDMA `link` state labels (trimmed text after `:`) are at most `32` characters matching ASCII alphanumerics plus `-_ `; Ethernet rows carry no `link` field.
- Maximum accepted rate is `1.0e15` B/s (`byte_rate` and `valid_network`); larger rates, counter decreases, `ifindex` replacements, missing counters, and non-advancing clocks produce `.None` (`"Gap"` in the browser).
- Stale formatting triggers at `age >= 3000` ms in live online mode (`"Stale · N s"`).

## Decision

[Isolate optional hardware probes and report shared memory once](../../adr/0004-optional-hardware-probes.md)
