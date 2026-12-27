# Registration navigation updates

Consolidation updates for `T12` covering `Registration`.

## `docs/adr/README.md`

Under `## Registration`:

- `[Bind each Spark to a permanent identity and a short-lived pairing code](0002-agent-identity.md)`
- `[Re-encode admitted observations and poll snapshots over HTTP](0300-observation-reencode-and-browser-polling.md)`

## `docs/REPO_NAVIGATION_MAP.md`

Replace the Registration row with:

| Task | Guide | Source | Tests |
|---|---|---|---|
| Register a Spark and see its first reading | [Registration](specification/registration/README.md) | `src/registration/**`, `deploy/agent/**` | `tests/blood/registration/**/*.blood`, `tests/cases/PAIR-01.py`, `tests/live/PAIR-01.py` |

## `docs/specification/README.md`

- Keep Journey 1 link: `1. [Start a private Hub](access/hub.md) and [pair each Spark](registration/pairing.md).`
- Replace the Registration row under `## Capabilities` with:

| Capability | Owns |
|---|---|
| [Registration](registration/README.md) | One-time Spark pairing, permanent machine identities, the native agent lifecycle, observation admission, shared wire and hook contracts, and browser snapshot polling |

## Other shared maps

- `docs/specification/stories.md`: no change needed (`| [Registration](registration/stories/pairing.md) | PAIR-01 |` remains valid).
- `docs/specification/implementation.md`: no change needed (`src/registration/**` and `deploy/agent/**` already map to `[Registration](registration/README.md)`, and duplicate `tests/support/agents.py` was removed in `T01`).
- `docs/DOCUMENTATION_GOVERNANCE.md`: no registration-specific updates needed.
- `docs/specification/references.md`: no registration-specific updates needed.
