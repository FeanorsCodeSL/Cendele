# Navigation fragment — Engineering (T11)

Updates for `T12` consolidation across shared index and governance pages.

## `docs/adr/README.md`

Add an `## Engineering` section listing both new decision records:

```markdown
## Engineering

- [Use pinned Blood 0.0.24 with C FFI adapters and server-rendered HTML](1100-blood-ffi-ssr-stack.md)
- [Stage each Cendelë role into an isolated temporary Blood workspace](1101-single-role-feature-staging.md)
```

## `docs/REPO_NAVIGATION_MAP.md`

Update the `Build and test a release` row (currently line 10) to include `tests/blood/**` in `Source` and reference both deterministic and live runners in `Tests`:

```markdown
| Build and test a release | [Engineering](specification/engineering/README.md) | `workspace.blood`, `.dockerignore`, `scripts/*.py`, `tests/support/**`, `tests/blood/**` | `python scripts/check.py all`, `python scripts/live.py all` |
```

Reminder for `T12` consolidation: add matching `tests/blood/<capability>/**/*.blood` suites to the domain capability rows in `docs/REPO_NAVIGATION_MAP.md` (`access/hub`, `registration/{agent,hub}`, `hardware/agent`, `history/hub`, `discovery/{agent,hub}`, `inference/hub`, `membership/hub`, `measurement/measure`).

## `docs/specification/README.md`

Update the `[Engineering](engineering/README.md)` row under `## Capabilities` to reflect its full ownership:

```markdown
| [Engineering](engineering/README.md) | Repository conventions, single-role Blood build staging, deterministic/live verification harnesses, and the documentation checker |
```

## `docs/DOCUMENTATION_GOVERNANCE.md`

- Keep the existing `## Enforcement` link `[Gate 1 commands](agents/verify.md#gate-1-deterministic-checks-reference)` (anchor preserved in `docs/agents/verify.md`).
- Add a row to `## Review triggers` for build staging and harness changes:

```markdown
| A change to build staging, Docker SDK targets or test harnesses | [Engineering](specification/engineering/README.md) and [verification](agents/verify.md) |
```

## `docs/specification/implementation.md`, `docs/specification/references.md` and `docs/specification/stories.md`

- `docs/specification/implementation.md`: already maps `scripts/docs/**` and `workspace.blood`, `.dockerignore`, `scripts/*.py`, `tests/support/**`, `tests/blood/**` to `Engineering` (duplicate `tests/support/agents.py` removed in `T01`); no further change needed.
- `docs/specification/references.md`: pinned Blood `0.0.24`, C interface, security policy, OpenSSL `SSL_CTX_new` and `feanors-dev-environment` (`a79aa14fbe294948b84d703dd18c6946c802ae35`) references are current and governed by `docs/adr/1100-blood-ffi-ssr-stack.md`; no change needed.
- `docs/specification/stories.md`: `Engineering` has no user-facing product contract; no row needed.
- `docs/knowledge-base.json` (`T12` finalization): remove temporary `excluded` entries so `1100` and `1101` are validated by `KB-ADR`, and enable `"story_citation_patterns": ["STORY:([A-Z]+-[0-9]{2})", "test \"([A-Z]+-[0-9]{2})\\b"]`.
