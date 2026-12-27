# T02 Coverage fragment · Access

Every passage from the prior `docs/specification/access/README.md` and `docs/specification/access/hub.md` mapped to its new home or removal reason.

## Prior `docs/specification/access/README.md`

| Prior passage | Status | Destination or reason |
|---|---|---|
| `## What it owns` (line 6) | `moved` | Rewritten in `docs/specification/access/README.md` (`## What it owns`) naming `/data` files, CLI commands, TLS lifecycle, HTTP security headers, rate limiting, CSRF, sessions, and `deploy/hub/*`. |
| `## How it behaves` (line 10) | `moved` | Expanded in `docs/specification/access/README.md` (`## How it behaves`) with brief summaries linked to `hub.md` and `sessions.md`. |
| `## Where to change it` (line 14) | `moved` | Converted to `| Change | Start in |` table in `docs/specification/access/README.md` covering all `src/access/**` and `deploy/hub/**` files; build composition stays `linked` to `docs/specification/engineering/README.md`. |
| `## Source and verification` (line 18) | `moved` | Converted to `| Behavior | Implementation | Tests |` table in `docs/specification/access/README.md` naming all source files and Blood/Python/live test suites. |
| `## Outcomes to preserve` (line 22) | `moved` | Converted to `| Outcome | How to check it | Proving test |` table in `docs/specification/access/README.md` with exact proving test names. |
| `## Surface` (lines 26–35) | `moved` | Converted to 4-column `| Entry point | Authorization | Side effects | Response |` table in `docs/specification/access/README.md`, splitting combined routes, adding `GET /logout` (`405`), and restricting `GET /assets/{file}` to `.css`/`.js`. |
| `## Architectural decisions` (lines 37–39) | `moved` | Kept `0001-local-hub-trust.md` and added `0200-hub-scrypt-mmap-threshold.md` in `docs/specification/access/README.md`. |
| `## Topics` (`hub.md`, `sessions.md`) (lines 41–42) | `moved` | Retained in `docs/specification/access/README.md` (`## Topics`) with one-line summaries for both topics. |
| `## Topics` (`stories/hub.md`) (line 43) | `dropped` | Product contracts are indexed by `docs/specification/stories.md` and are never listed under a capability's `## Topics`. |

## Prior `docs/specification/access/hub.md`

| Prior passage | Status | Destination or reason |
|---|---|---|
| Scope line linking `0001-local-hub-trust.md` and `README.md` (line 4) | `moved` | Updated scope opener in `docs/specification/access/hub.md` linking `README.md` (installation commands) and `sessions.md`, with `0001-local-hub-trust.md` under `## Decisions`. |
| Default Hub target in `deploy/hub/Dockerfile` (line 6, sentence 1) | `moved` | `docs/specification/access/hub.md` (`## Container runtime and allocator`). |
| Native agent Spark driver headers statement (line 6, sentence 2) | `dropped` | Duplicated fact owned by `docs/specification/hardware/gpu.md` and `docs/specification/engineering/README.md`. |
| Separate measurement CLI build statement (line 6, sentences 3–4) | `dropped` | Duplicated fact owned by `docs/specification/measurement/README.md` and `docs/specification/measurement/comparison.md`. |
| `MALLOC_MMAP_THRESHOLD_=1048576` and `32 MiB` scrypt allocation (line 8, sentences 1–2 and 4) | `moved` | Runtime setting moved to `docs/specification/access/hub.md` (`## Container runtime and allocator`, `## Limits`); architectural rationale moved to `docs/adr/0200-hub-scrypt-mmap-threshold.md`. |
| Imperative resident/peak memory measurement instruction (line 8, sentences 3 and 5) | `dropped` | Measurement procedure and peak inclusion belong to `docs/specification/measurement/comparison.md` and `tests/hardware/protocol.md`. |
| `## Identity` step 1 (`hub init`, `/data`, scrypt verifier, `hub.db`, `issuer.key`, `issuer.crt`) (line 12) | `moved` | `docs/specification/access/hub.md` (`## Volume initialization`, `## Limits`), adding empty-`/data` `flock`, `HOST` rules, password bounds, and initial `active.pem`. |
| `## Identity` step 2 (`hub serve`, validation, `active.pem`, leaf-then-issuer, damaged volume) (line 13) | `moved` | `docs/specification/access/hub.md` (`## State validation and TLS identity`), adding exact `secure_file()` and `verify_leaf()` rules and expired-`active.pem` `503` behavior. |
| `## Identity` step 3 (`renewal_due`, `hub_renew`, `hub_reload`, `/data/renewal.failed`, issuer replacement) (line 14) | `moved` | `docs/specification/access/hub.md` (`## Certificate renewal and hot reload`, `## Limits`), adding `hub_reload()` exit `1` on invalid certificate or changed identity. |
| `## Browser requests` step 1 (authority, foreign origins, challenge, 5 failures/60 s `429`) (line 18) | `moved` | `docs/specification/access/sessions.md` (`## Request dispatch and security headers`, `## Administrator sign-in, rate limiting, and sessions`, `## Limits`). |
| `## Browser requests` step 2 (session cookie, 32 verifiers / 12 h in SQLite, restart persistence, `no-store`) (line 19) | `moved` | `docs/specification/access/sessions.md` (`## Request dispatch and security headers`, `## Administrator sign-in, rate limiting, and sessions`, `## Limits`), correcting `Cache-Control: no-store` and security headers to apply to every Hub response. |
| `## Browser requests` step 3 (origin/CSRF on browser writes, logout revocation, redirect, unauthenticated `401`) (line 20) | `moved` | `docs/specification/access/sessions.md` (`## Request dispatch and security headers`), correcting unauthenticated `GET` -> `303 /login` vs `/api/` and `POST` -> `401`, originless `POST /api/v1/` pass-through, and `GET /logout` -> `405`. |
