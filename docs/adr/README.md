# Decision records

One record per decision that explains today's behavior, grouped by capability. A record's title states the choice; one paragraph gives the context, the decision, the reason and the rejected alternative; a `Governs` line links what it governs. The rules are in [Documentation governance](../DOCUMENTATION_GOVERNANCE.md#principles).

## Access

- [Keep a local issuer and one administrator](0001-local-hub-trust.md)
- [Isolate Hub scrypt password memory from heap reuse](0200-hub-scrypt-mmap-threshold.md)

## Registration

- [Bind each Spark to a permanent identity and a short-lived pairing code](0002-agent-identity.md)
- [Re-encode admitted observations and poll snapshots over HTTP](0300-observation-reencode-and-browser-polling.md)

## Hardware

- [Isolate optional hardware probes and report shared memory once](0004-optional-hardware-probes.md)
- [Read shared telemetry through verified DGX Spark driver layouts](0012-spark-driver-layouts.md)

## History

- [Keep one volatile window anchored to Hub receipt time](0003-receipt-time-window.md)
- [Bind one wall-clock epoch per boot and bound snapshot memory](0500-fixed-wall-epoch-and-snapshot-bounds.md)

## Discovery

- [Find engines from their processes and identify them before reading](0013-engine-discovery.md)
- [Remove a service from live views after 30 seconds of confirmed absence](0017-confirm-service-departure.md)
- [Link the agent with an HTTP-only libcurl build](0010-agent-http-dependencies.md)
- [Subordinate model aliases with safe-name redaction and shed histogram buckets first](0600-model-name-redaction-and-bucket-shedding.md)

## Inference

- [Derive rates within a continuous service run](0007-service-counter-identity.md)
- [Give every engine the same numbers and keep averages out of live speed](0014-unified-engine-numbers.md)
- [Withhold unbounded percentiles, unsafe integer counters, overlapping scopes, and unverified totals](0700-bounded-percentile-and-scope-withholding.md)

## Membership

- [Require corroboration before grouping workers](0006-membership-evidence.md)
- [Persist match choices in Hub storage with revision checks and provider sentinel](0800-durable-match-choices-and-revision-concurrency.md)
- [Attribute workers to one deployment by engine and port](0016-group-attribution.md)

## Overview

- [Keep one selected second across the dashboard](0008-shared-selection.md)
- [Show every model service on the overview and the busiest port on each card](0015-every-model-on-the-overview.md)

## Measurement

- [Compare inference with matched monitoring trials](0009-paired-overhead-evidence.md)

## Engineering

- [Use pinned Blood 0.0.24 with C FFI adapters and server-rendered HTML](1100-blood-ffi-ssr-stack.md)
- [Stage each Cendelë role into an isolated temporary Blood workspace](1101-single-role-feature-staging.md)
- [Publish multi-architecture GHCR Hub images and deterministic ARM64 Spark packages](1102-release-packaging-and-distribution.md)
- [Report every independent suite failure before tagging](1103-test-reliability.md)
