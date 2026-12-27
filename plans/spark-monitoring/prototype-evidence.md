# Blood feasibility experiments

These are disposable probes from 2026-12-27 for [the Cendelë investigation](investigation.md). No application or deployment was created. All host samples describe Docker Desktop's Linux VM. No Spark, TrueNAS, GPU or model was contacted.

## Environment

- Local Ubuntu 24.04 x86-64 container, 4 CPU limit, 6 GiB memory limit. Clang 18.1.3, Blood 0.0.24, OpenSSL 3.0.13, Ubuntu libcurl 8.5.0.
- The [Linux x86-64 release](https://github.com/anomalyco/blood/releases/tag/v0.0.24) archive matched its published SHA-256 `e17a873659d8efbc8b772a50fdfda5d4caa34918f03d69b7bbc519028aceda94`. All native probes used `blood build --release --opt s`.
- A first ARM64 link lacked target startup objects. Adding the ARM64 GNU cross-toolchain and target glibc development files enabled `--target linux-arm64`. QEMU user mode with the target sysroot ran the sampler. This verifies the instruction set and link, leaving hardware counters and performance open.

- The final uncached native release run (`BLOOD_NO_VERDICT_CACHE=1 blood test --release --engine native`) executed 10 tests across three isolated packages. All 10 passed. They cover parsing, retention and counting only.

## Sampling and transport

The Blood program read `MemTotal` and `MemAvailable` from `/proc/meminfo` and cumulative `some total` from `/proc/pressure/memory`. It encoded a sequence number and three optional integers as JSON. Three parser tests passed for zero versus absence, unexpected units, missing pressure fields and reordered lines. The first sampler executable measured 269,344 bytes on x86-64 and 277,368 bytes on ARM64. Three unslept runs of 10,000 readings to a file took 0.18–0.20 s each. A 250 ms sleep loop emitted all 70 samples.

Two variants sent the same JSON over persistent HTTPS to a disposable Python receiver on container loopback. A narrow C adapter linked either libcurl or OpenSSL through Blood’s foreign function interface. Each completed six spaced requests over one connection, then 1,000 sequential requests in a separate burst. With an untrusted certificate or an incorrect peer name each client rejected the connection. The receiver logged zero requests from the negative cases. These checks cover peer verification on loopback only. They do not exercise agent pairing, credential rotation, browser trust, or the real Hub.

The first concurrent run exposed a flaw in the test fixture. A single-threaded receiver held one persistent connection and the second client timed out. The repeat used an independent handler per connection.

For the repeat, three independent Blood processes each read the counters, produced JSON, then slept for 1,000 ms, 35 times. This is a fixed-delay loop. Sampling and sending add to the period. Each encrypted client delivered 35 consecutive readings over one persistent connection. The sampler wrote its 35 lines locally. Observations from `/proc/<pid>/smaps_rollup` at 10, 20 and 30 seconds include resident mapped libraries.

| Process | RSS in KiB at all three observations | PSS in KiB, range |
|---|---:|---:|
| Sampler only | 2,068 | 656–682 |
| Sampler using Ubuntu libcurl | 12,300 | 7,791–7,821 |
| Sampler using a narrow OpenSSL adapter | 7,636 | 3,219–3,221 |

RSS includes shared pages in full. PSS apportions them among users. The OpenSSL experiment only accepts a fixed loopback HTTP 204 response. It has no production HTTP parser, reconnect policy or bounded network scheduler. A [reused libcurl handle](https://curl.se/libcurl/c/curl_easy_perform.html) provides a broader client. Compare a smaller library build or a maintained transport adapter before choosing. Both trials used established TLS libraries, including [certificate name verification](https://docs.openssl.org/3.0/man3/SSL_set1_host/).

GPU libraries, model discovery, model metrics and the deployment network were absent. These numbers do not estimate the cost of the complete agent on GB10. Repeat with the [hardware validation protocol](spark-telemetry.md#open-questions-and-hardware-validation).

## Rolling history

Blood modeled 900 one-second slots per host, each storing 32 unsigned 64-bit values, a 64-bit tick and a 32-bit availability mask in three flat vectors. At three hosts the arrays contain 723,600 bytes before allocation overhead. This excludes service-level time series, network buffers and the web server.

Three tests passed for time expiry, gap preservation on slot reuse, missing versus zero values and independent hosts. Accelerating 86,400 simulated seconds through the buffer with a ten-second interruption on one host returned 900, 890 and 900 valid points. Peak resident memory for the history process was 2,448 KiB. It represents the isolated data structure under synthetic load.

## Counting one generation counter once

Four Blood tests used supplied service and counter identities for the same sampling interval. Two names for one observed counter of 42 tokens/s plus a worker with no reading yielded 42. Independent sources sharing a name and reporting 42 and 26 yielded 68. A stale report alone yielded unknown, while a fresh zero yielded zero. Conflicting readings for one identity made the example withhold the total.

This establishes that display names and worker count cannot be the aggregation key. The simulation supplied identities and freshness flags. It did not infer them from deployed workloads. Preserve independent engine series even at a shared endpoint. [Service discovery](auto-discovery.md) records the remaining uncertainty.

## Browser study

Blood generated a static HTML view with inline SVG from synthetic measurements. The [desktop](overview-1376.png) and [phone](overview-390.png) captures show one service, three Sparks, a pressure event and a gap in GPU activity. Chromium rendered the study at widths 320, 390, 768 and 1,376 CSS pixels without horizontal overflow. A mobile time-axis correction preserves the last timestamp. These captures demonstrate layout only. They do not establish live updates, interaction latency or a causal diagnosis.
