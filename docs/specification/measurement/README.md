# Measurement
[System specification](../README.md)

## What it owns

The offline comparison of operator-collected aggregate trials from both Hub placements, including the measurements needed to interpret the difference.

## How it behaves

Compare paired observations with monitoring off and on. Group comparable repetitions, retain target misses, and distinguish incomplete evidence from measured zero. The [operator protocol](../../../tests/hardware/protocol.md) defines the collection procedure.

## Where to change it

Change the command in `src/measurement/main.blood` and comparison rules in `src/measurement/report.blood`. Keep the [format](comparison.md) and [protocol](../../../tests/hardware/protocol.md) consistent.

## Source and verification

[Source](../../../src/measurement/package.blood) · [Product contract](stories/comparison.md) · [Verification playbook](../../agents/verify.md)

## Outcomes to preserve

An inconclusive result explains what prevented comparison. Neither a favorable resource number nor a local rehearsal establishes the effect on real inference.

## Surface

| Entry | Result |
|---|---|
| `cendele measure compare --input TRIALS --output REPORT` | Read a local aggregate file and produce a human-readable report. The command has no deployment or workload controls. |

## Architectural decisions

- [Compare inference with matched monitoring trials](../../adr/0009-paired-overhead-evidence.md)

## Topics

- [Compare trial records](comparison.md)
- [Product contract](stories/comparison.md)
