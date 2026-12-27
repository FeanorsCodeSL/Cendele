# T04 navigation fragment — Hardware

## `docs/adr/README.md`

Retain the existing `## Hardware` group (no new ADR files added in T04; titles unchanged):

```markdown
## Hardware

- [Isolate optional hardware probes and report shared memory once](0004-optional-hardware-probes.md)
- [Read shared telemetry on a matching DGX Spark driver](0011-spark-driver-telemetry.md)
```

## `docs/REPO_NAVIGATION_MAP.md`

Update the `Hardware` row to include `tests/blood/hardware/agent/*.blood` in the `Tests` column:

```markdown
| Read Spark hardware and link traffic | [Hardware](specification/hardware/README.md) | `src/hardware/**` | `tests/blood/hardware/agent/*.blood`, `tests/cases/HOST-01.py`, `tests/live/HOST-01.py` |
```

## `docs/specification/README.md`

Keep the journey link `[hardware readings](hardware/readings.md)` and update the `Hardware` row in `## Capabilities` to match the capability scope:

```markdown
| [Hardware](hardware/README.md) | Bounded Linux memory pressure, thermal, GPU, and network collectors and per-Spark hardware presentation |
```

## Unchanged shared maps

- `docs/specification/stories.md`: keep `| [Hardware](hardware/stories/readings.md) | HOST-01 |`.
- `docs/specification/implementation.md`: keep ``| `src/hardware/**` | [Hardware](hardware/README.md) |``.
- `docs/DOCUMENTATION_GOVERNANCE.md`: no T04 updates required.
- `docs/specification/references.md`: no T04 updates required.
