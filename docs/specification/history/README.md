# History
[System specification](../README.md)

## What it owns

The live 900-second window, assignment to Hub time, point selection, contact and sensor freshness, and the dashboard history cache.

## How it behaves

Each accepted report updates one slot. Browser requests read that same window, including any gaps. Every slot has one display time for the lifetime of the Hub process. Changes in sensor availability and loss of machine contact have distinct warning thresholds.

## Where to change it

Use `window.blood` for admission and retention, `freshness.blood` for status and age, `snapshot.blood` for the HTTP view and `assets/history.js` for the browser cache and selection.

## Source and verification

[Source](../../../src/history/package.blood) · [Product contract](stories/window.md) · [Verification playbook](../../agents/verify.md)

## Outcomes to preserve

Additional viewers never trigger collection. An outage leaves gaps. An observed zero remains a value. Clock changes cannot relabel, evict or reorder readings. Restart invalidates old cursors and preserves only durable settings and identities.

## Surface

| Entry | Result |
|---|---|
| `GET /api/v1/snapshot?cursor=…` | Read current contact state and new or corrected slots |
| `report_admitted`, `snapshot_view` | Assign an accepted report and project the common window |
| `window.cendele.history` | Look up points and select an exact second |
| `cendele:history`, `cendele:selection`, `cendele:reset` | Publish browser history, selection or replacement state |

## Architectural decisions

- [Keep one volatile window anchored to Hub receipt time](../../adr/0003-receipt-time-window.md)

## Topics

- [Observation window and contact state](window.md)
- [Snapshot pagination and browser cache](snapshot.md): Cursor pagination, page and queued payload budgets, and browser history cache.
- [Contact and sensor freshness](freshness.md): Missing, stale, and offline thresholds, freshness keys, and initial-render hooks.
- [Product contract](stories/window.md)
