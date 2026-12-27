# T02 Navigation fragment · Access

## `docs/adr/README.md`

Under `## Access`:

```markdown
- [Keep a local issuer and one administrator](0001-local-hub-trust.md)
- [Isolate Hub scrypt password memory from heap reuse](0200-hub-scrypt-mmap-threshold.md)
```

## `docs/REPO_NAVIGATION_MAP.md`

Update the `Access` row:

```markdown
| Change Hub access and trust | [Access](specification/access/README.md) | `src/access/**`, `deploy/hub/**` | `tests/blood/access/hub/*.blood`, `tests/cases/HUB-*.py`, `tests/live/HUB-*.py` |
```

## `docs/specification/README.md`

Under `## Capabilities`, update the `Access` row:

```markdown
| [Access](access/README.md) | Private Hub state, local issuer, TLS renewal, administrator sign-in, session cookies, and the protected page shell |
```

Under `## Journeys`, line 7 (`1. [Start a private Hub](access/hub.md) and [pair each Spark](registration/pairing.md).`) remains valid without changes.

## `docs/DOCUMENTATION_GOVERNANCE.md`

Under `## Review triggers`, update the packaging and private trust row:

```markdown
| A change to packaging or private trust | [Setup](../README.md), [Hub trust and renewal](specification/access/hub.md) and [verification](agents/verify.md) |
```

## Unchanged shared maps

- `docs/specification/stories.md`: already lists `| [Access](access/stories/hub.md) | HUB-01, HUB-02 |`.
- `docs/specification/implementation.md`: already maps `src/access/**` and `deploy/hub/**` to `[Access](access/README.md)`.
- `docs/specification/references.md`: already links OpenSSL 3.0 `SSL_CTX_new` and Blood `v0.0.24`.
