# T5 — Discover locally served vLLM models without host administration

Status: Doing

Branch: t5-discovery

Worktree: .worktrees/t5-discovery

Session: spark-monitoring

Display automatic local service discovery and model changes even when workers have no serving endpoint. Read one bounded metrics response per local service each second and cache permitted model inventory separately. Keep service failure independent of hardware collection.

- Mapped User Stories — FIND-01
- Blocked by: T2
- Own `src/discovery/package.blood`, `src/discovery/local.blood`, `src/discovery/inventory.blood`, `src/discovery/metrics.blood`, `src/discovery/panel.blood`, `src/discovery/native/**`, `src/discovery/assets/**`, `tests/cases/FIND-01.py` and `tests/live/FIND-01.py`.
- Contract — Publish sanitized `ServiceEvidence`, canonical local service identity, generation, alias list, current peer observations and typed counter/gauge/histogram samples through the T2 interfaces. Register a service list panel. Reuse one metrics acquisition between discovery and inference. Query only the local allowlist. Reject redirects, excessive responses and sensitive name material. Never read arbitrary process arguments or credentials.

## Verification

- FIND-01 Gate 1 — `python scripts/check.py FIND-01`. Start a serving endpoint, add a second name and replace its model. Show the names under the same service until replacement. When access is denied, a response is malformed, or the service stops, keep hardware visible and suppress unverified names. Test safe labels from metrics alone, restricted bindings, redirects, oversized replies and an inventory refresh without a second metrics read.
- FIND-01 Gate 2 — `python scripts/live.py FIND-01`. Run two successive model inventories on a registered test host, then withdraw the endpoint. Capture discovery, replacement and the service warning while that Spark continues to report hardware. Confirm discovery with an authorized running model.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](../delivery.md#verification-contract) and attach the observations to the ticket.

## Documents to update

- `docs/specification/discovery/README.md` and `docs/specification/discovery/models.md` for the behavior and public surface above.
- `docs/specification/discovery/stories/models.md` for FIND-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0005-bounded-local-discovery.md` and `docs/adr/README.md` for the discovery decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for discovery and `src/discovery/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for FIND-01.
- `GLOSSARY.md` (serving endpoint, alias, service generation).
