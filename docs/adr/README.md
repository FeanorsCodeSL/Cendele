# Decision records

One record per decision that explains today's behavior, grouped by capability. A record's title states the choice; one paragraph gives the context, the decision, the reason and the rejected alternative; a `Governs` line links what it governs. The rules are in [Documentation governance](../DOCUMENTATION_GOVERNANCE.md#principles).

## Access

- [Keep a local issuer and one administrator](0001-local-hub-trust.md)

## Registration

- [Bind each Spark to a permanent identity and a short-lived pairing code](0002-agent-identity.md)

## Hardware

- [Isolate optional hardware probes and report shared memory once](0004-optional-hardware-probes.md)
- [Read shared telemetry on a matching DGX Spark driver](0011-spark-driver-telemetry.md)

## History

- [Keep one volatile window anchored to Hub receipt time](0003-receipt-time-window.md)

## Discovery

- [Discover serving endpoints from bounded local evidence](0005-bounded-local-discovery.md)
- [Link the agent with an HTTP-only libcurl build](0010-agent-http-dependencies.md)

## Inference

- [Derive rates within a continuous service run](0007-service-counter-identity.md)

## Membership

- [Require corroboration before grouping workers](0006-membership-evidence.md)

## Overview

- [Keep one selected second across the dashboard](0008-shared-selection.md)

## Measurement

- [Compare inference with matched monitoring trials](0009-paired-overhead-evidence.md)
