# Overview
[System specification](../README.md)

## What it owns

The overview and Spark detail timeline, selection links, live and disconnected state, and accessible navigation across devices.

## How it behaves

Select a moment on the overview and open a Spark to compare its hardware with the service readings at that second. Returning keeps the same moment until it expires. Live contact warnings stay visible while viewing history.

## Where to change it

Change the overview in `page.blood`, Spark details in `details.blood`, and pointer, keyboard, touch and responsive behavior in `assets/timeline.js` and `assets/overview.css`.

## Source and verification

[Source](../../../src/overview/package.blood) · [Product contract](stories/timeline.md) · [Verification playbook](../../agents/verify.md)

## Outcomes to preserve

An exact missing second displays a gap. Changing screens cannot substitute a nearby value. Unresolved deployments stay out of eligible totals. Expired and disconnected views explain their state in text.

## Surface

| Entry | Result |
|---|---|
| `/` | Compare eligible generation and queue counts with latency, cache use and individual Sparks |
| `/sparks/{agentId}` | Inspect one Spark at the selected time |
| `?at=BOOT.TICK` | Carry the Hub instance and selected second between screens |

## Architectural decisions

- [Keep one selected second across the dashboard](../../adr/0008-shared-selection.md)

## Topics

- [Compare a selected second](timeline.md)
- [Product contract](stories/timeline.md)
