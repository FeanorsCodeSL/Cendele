# Measurement navigation fragment (T10)

Index and router updates required during `T12` consolidation for the `Measurement` capability.

## `docs/adr/README.md`

Retain under `## Measurement` (unchanged title and target):

```markdown
- [Compare inference with matched monitoring trials](0009-paired-overhead-evidence.md)
```

## `docs/REPO_NAVIGATION_MAP.md`

Replace the `Measurement` row (adding `tests/blood/measurement/measure/*.blood`):

```markdown
| Compare monitoring overhead across placements | [Measurement](specification/measurement/README.md) | `src/measurement/**`, `tests/hardware/**` | `tests/blood/measurement/measure/*.blood`, `tests/cases/COST-01.py`, `tests/live/COST-01.py` |
```

## `docs/specification/README.md`

Replace the `Measurement` row under `## Capabilities`:

```markdown
| [Measurement](measurement/README.md) | Offline matched-trial comparison CLI (`cendele measure compare`), resource target checks, and physical-hardware collection procedure |
```

## `docs/specification/stories.md`

Retain unchanged:

```markdown
| [Measurement](measurement/stories/comparison.md) | COST-01 |
```

## `docs/DOCUMENTATION_GOVERNANCE.md`

Retain the existing measurement review-trigger row unchanged:

```markdown
| A benchmark definition, denominator, target or matching rule | [Comparison](specification/measurement/comparison.md), [trial protocol](../tests/hardware/protocol.md), [engineering](specification/engineering/README.md#your-change) and [verification](agents/verify.md) |
```

## `docs/specification/implementation.md`

Retain both rows unchanged:

```markdown
| `src/measurement/**` | [Measurement](measurement/README.md) |
| `tests/hardware/**` | [Measurement](measurement/README.md) |
```

## `docs/specification/references.md`

No measurement-specific additions required.
