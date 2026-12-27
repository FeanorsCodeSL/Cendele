# Navigation fragment · Discovery

Shared index updates required for `discovery` during consolidation (`T12`).

## `docs/adr/README.md`

Replace the `## Discovery` list with:

```markdown
## Discovery

- [Discover serving endpoints from bounded local evidence](0005-bounded-local-discovery.md)
- [Link the agent with an HTTP-only libcurl build](0010-agent-http-dependencies.md)
- [Subordinate model aliases with safe-name redaction and shed histogram buckets first](0600-model-name-redaction-and-bucket-shedding.md)
```

## `docs/REPO_NAVIGATION_MAP.md`

Update the `Discovery` row to include Blood unit tests:

```markdown
| Discover local vLLM services and model changes | [Discovery](specification/discovery/README.md) | `src/discovery/**` | `tests/cases/FIND-01.py`, `tests/live/FIND-01.py`, `tests/blood/discovery/**/*.blood` |
```

## `docs/specification/README.md`

Update the `Discovery` row in `## Capabilities` (keep step 2 in `## Journeys` linking `discovery/models.md`):

```markdown
| [Discovery](discovery/README.md) | Local vLLM binding allowlist, `/metrics` and `/v1/models` scraping, service generations, safe model naming, and coordination-peer diagnostics |
```

## Unchanged shared maps

- `docs/specification/stories.md`: already lists `| [Discovery](discovery/stories/models.md) | FIND-01 |`.
- `docs/specification/implementation.md`: already maps `src/discovery/**` to `[Discovery](discovery/README.md)`.
- `docs/DOCUMENTATION_GOVERNANCE.md`: no Discovery-specific trigger change required.
- `docs/specification/references.md`: no Discovery-specific reference update required.
