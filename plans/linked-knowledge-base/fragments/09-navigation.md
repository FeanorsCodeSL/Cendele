# Overview navigation fragment

## `docs/adr/README.md`

Replace the `## Overview` list with:

```markdown
## Overview

- [Keep one selected second across the dashboard](0008-shared-selection.md)
- [Show one representative engine and the busiest port on the overview](0900-representative-engine-and-busiest-port.md)
```

## `docs/specification/README.md`

Replace the `Overview` row in `## Capabilities` with:

```markdown
| [Overview](overview/README.md) | Synchronized 15-minute overview and Spark detail timeline, URL selection state, responsive navigation, and disconnect/expiry presentation |
```

`## Journeys` step 3 already links `[Select a slowdown](overview/timeline.md)` and needs no change.

## Other shared maps

- `docs/REPO_NAVIGATION_MAP.md`: existing `Overview` row (`src/overview/**`, `tests/cases/VIEW-01.py`, `tests/live/VIEW-01.py`) is accurate; Overview has no `tests/blood/overview/**` suite.
- `docs/specification/stories.md`: existing `[Overview](overview/stories/timeline.md) | VIEW-01` row is accurate.
- `docs/specification/implementation.md`: existing `` `src/overview/**` | [Overview](overview/README.md) `` row is accurate.
- `docs/DOCUMENTATION_GOVERNANCE.md`: no Overview-specific changes needed.
- `docs/specification/references.md`: no Overview-specific changes needed.
