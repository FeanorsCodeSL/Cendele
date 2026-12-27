# Engineering
[System specification](../README.md)

How to change this repository: the rules to read for each kind of change, when the change is done, and the conventions the code follows. Terms are in the [glossary](../../../GLOSSARY.md).

## What it owns

The repository's conventions, the documentation checker `scripts/docs/check_knowledge_base.py` and its configuration `docs/knowledge-base.json`.

## Your change

| Your change | Rules to read | Done when |
|---|---|---|
| Any change | [Documentation governance](../../DOCUMENTATION_GOVERNANCE.md) | The documents the [review triggers](../../DOCUMENTATION_GOVERNANCE.md#review-triggers) name are updated and the [Gate 1 commands](../../agents/verify.md#gate-1-deterministic-checks-reference) exit `0` |
| Engineering work | [Shared engineering rules](../references.md) | The applicable handbook checks pass |
| Measurement or benchmark change | [Trial protocol](../../../tests/hardware/protocol.md) and [comparison](../measurement/comparison.md) | Recompute known pairs, denominators, target boundaries and missing-data outcomes through the release CLI. Identify hardware evidence separately. |

## Conventions

Use `Cendelë` in text for people and `cendele` for command names.

[The build script](../../../scripts/build.py) stages one role at a time in a temporary pinned Blood workspace. A feature manifest at `src/<area>/feature.json` declares role keys, each with optional `requires` (area names), `files` (paths relative to that area), `link` (FFI arrays) `extern` (a local `.ffi` file of additional operations on the role’s native service), `shared` (schema files compiled in both role namespaces) and `hooks` (Blood statements keyed by registry function). Staging resolves dependencies in stable name order and rejects missing prerequisites and duplicate files. Assets from each area share a flat name space. Production and deterministic test images differ at the compile-time `CENDELE_TESTING` flag.

Keep compiler tests in `tests/blood/<area>/<role>/*_tests.blood`. They use the namespace of the staged role. Use `python scripts/check.py ID` and `python scripts/live.py ID` with a story ID or `all`. [The harness](../../../scripts/harness.py) reads fourth-level story headings from product contracts. Put `STORY:ID` strings in the matching `tests/cases/ID.py` and `tests/live/ID.py`. The [playbook](../../agents/verify.md) lists prerequisites and artifacts.

Release and test images use the role-specific SDKs in the [Dockerfile](../../../deploy/hub/Dockerfile). The agent SDK supplies the [HTTP archive](../discovery/models.md#select-local-sources) and checksum-pinned [NVIDIA headers](../hardware/readings.md#read-the-gpu). Staging copies the headers inside the Blood package and enables the matching GPU reader. A direct invocation of `scripts/build.py` in the base toolchain uses system libcurl and the NVML adapter for development. Measure exported builds.

## Architectural decisions

No decision record governs this capability.
