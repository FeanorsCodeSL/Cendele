# History navigation fragment

Shared index and router updates required for `history` during T12 consolidation.

## docs/adr/README.md

Under `## History`:

```markdown
## History

- [Keep one volatile window anchored to Hub receipt time](0003-receipt-time-window.md)
- [Bind one wall-clock epoch per boot and bound snapshot memory](0500-fixed-wall-epoch-and-snapshot-bounds.md)
```

## docs/REPO_NAVIGATION_MAP.md

Update the History row to include the Blood unit test suite:

```markdown
| Inspect history and identify missing readings | [History](specification/history/README.md) | `src/history/**` | `tests/blood/history/hub/*.blood`, `tests/cases/LIVE-01.py`, `tests/live/LIVE-01.py`, `tests/cases/LIVE-02.py`, `tests/live/LIVE-02.py` |
```

## docs/specification/README.md

Update Journey 3 to point `missing readings` at `history/freshness.md` and update the `History` row in `## Capabilities`:

```markdown
3. [Select a slowdown](overview/timeline.md) and compare [inference rates](inference/performance.md) with [hardware readings](hardware/readings.md). Check [missing readings](history/freshness.md) before drawing conclusions.
```

```markdown
| [History](history/README.md) | Volatile 900-second Hub receipt-time window, cursor-paginated snapshots, contact/sensor freshness tracking, and the browser history cache |
```

## Unchanged shared files

- `docs/specification/stories.md`: already links `[History](history/stories/window.md)` for `LIVE-01, LIVE-02`.
- `docs/specification/implementation.md`: already maps `src/history/**` to `[History](history/README.md)`.
- `docs/specification/references.md`: no History-specific external reference additions.
- `docs/DOCUMENTATION_GOVERNANCE.md`: no History-specific trigger or ownership additions.
