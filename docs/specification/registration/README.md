# Registration
[System specification](../README.md)

Read this for one-time Spark pairing, permanent machine identities, credential rotation, the native agent lifecycle, observation admission, shared wire and hook contracts, and browser snapshot polling. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

One-time Spark pairing, permanent machine identities, credential rotation, the native read-only agent CLI and systemd service, authenticated session and observation admission, the shared `Observation` and `Snapshot` wire schema, build-time agent and Hub extension hooks, and the browser's shared one-second snapshot reader and roster updater (`src/registration/**`, `deploy/agent/**`).

## How it behaves

<<<<<<< HEAD
- The administrator issues a 10-minute one-use pairing code (accepted case-insensitively as 32 hex characters on both the agent CLI and Hub) for a unique display name or for replacing an existing Spark's credential; the Hub opens `/data/hub.db` through the shared `1500 ms` SQLite busy timeout, while the native agent verifies the Hub's two-certificate TLS chain and pinned SHA-256 issuer fingerprint before submitting the code with a `4000 ms` pairing timeout and stores its private identity locally ([Pairing, credentials, and agent installation](pairing.md)).
- The agent opens a volatile Hub session, samples `/proc/meminfo` and registered collector hooks on a monotonic one-second schedule, and posts version-1 observations within a `<= 1000 ms` tick upload budget with strictly increasing sequence and tick values, backing off 1, 2, and 4 seconds on transient failures and exiting with status `1` on `401`; the Hub enforces admission caps (including `<= 2^53 - 1` on envelope, memory, and service outage integers while deferring invalid inference metrics to downstream per-field withholding) and re-encodes valid reports to strip unknown fields ([Observation reporting and admission](reporting.md)).
=======
- The administrator issues a 10-minute one-use pairing code for a unique display name or for replacing an existing Spark's credential (with the displayed pairing command appending `:443` when accessed via a bare HTTPS `Host` header); the Hub opens `/data/hub.db` through the shared `1500 ms` SQLite busy timeout, while the native agent verifies the Hub's two-certificate TLS chain and pinned SHA-256 issuer fingerprint before submitting the code with a `4000 ms` pairing timeout and stores its private identity locally ([Pairing, credentials, and agent installation](pairing.md)).
- The agent opens a volatile Hub session, samples `/proc/meminfo` and registered collector hooks on a monotonic one-second schedule, and posts version-1 observations within a `<= 1000 ms` tick upload budget with strictly increasing sequence and tick values, backing off 1, 2, and 4 seconds on transient failures and exiting with status `1` on `401` ([Observation reporting and admission](reporting.md)).
<<<<<<< HEAD
<<<<<<< HEAD
>>>>>>> fix/pairing-command-port-443
- Shared wire structs in `contracts.blood` and build-time Blood extension hooks connect hardware, history, discovery, inference, membership, and overview to the admission stream, while `snapshot.js` and `roster.js` poll `GET /api/v1/snapshot` once per second and reload the overview when the Spark roster changes ([Shared wire, hook, and browser contracts](contracts.md)).
=======
- Shared wire structs in `contracts.blood` and build-time Blood extension hooks connect hardware, history, discovery, inference, membership, and overview to the admission stream, while server-rendered cards (`memory_reading`) and browser polling (`snapshot.js`, `roster.js`) both render nonzero memory below `0.005 GiB` as `"<0.01 GiB"`, keep measured zero as `"0 GiB"`, poll `GET /api/v1/snapshot` once per second, and reload the overview when the Spark roster changes ([Shared wire, hook, and browser contracts](contracts.md)).
>>>>>>> fix/tiny-memory-ssr-label
=======
- Shared wire structs in `contracts.blood` and build-time Blood extension hooks connect hardware, history, discovery, inference, membership, and overview to the admission stream, while `snapshot.js` and `roster.js` poll `GET /api/v1/snapshot` once per second, emit `cendele:disconnected` once when entering the disconnected state (including initial-load failures before any snapshot succeeds, without repeating across failed retries) and reload the overview when the Spark roster changes ([Shared wire, hook, and browser contracts](contracts.md)).
>>>>>>> fix/overview-marker-port-disconnect

## Where to change it

| Change | Start in |
|---|---|
| Pairing codes, display-name rules, and cancellation | `src/registration/pairing.blood`, `src/registration/native/hub_registration.c` |
| Agent sessions and observation admission | `src/registration/ingest.blood`, `src/registration/native/hub_registration.c` |
| Add Spark, Spark detail pages, and `/api/v1/snapshot` handler | `src/registration/roster.blood`, `src/registration/assets/roster.css` |
| Shared wire structs and observation field validation | `src/registration/contracts.blood` |
| Agent CLI (`pair`, `run`), state checks, and TLS pinning | `src/registration/main.blood`, `src/registration/native/agent_state.c`, `src/registration/native/agent_https.c` |
| Monotonic sampling loop, `/proc/meminfo`, and retry backoff | `src/registration/sampler.blood` |
| Agent collector extension hooks | `src/registration/registry.blood` |
| Browser snapshot polling (`window.cendele`) and roster reload | `src/registration/assets/snapshot.js`, `src/registration/assets/roster.js` |
| Hub feature manifest, FFI bindings, and agent package link config | `src/registration/feature.json`, `src/registration/registration.ffi`, `src/registration/package.blood` |
| Native agent installer and systemd service unit | `deploy/agent/install.sh`, `deploy/agent/cendele-agent.service` |

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Pairing, credentials, and agent installation](pairing.md) | `src/registration/pairing.blood`, `src/registration/roster.blood`, `src/registration/main.blood`, `src/registration/native/hub_registration.c`, `src/registration/native/agent_https.c`, `src/registration/native/agent_state.c`, `deploy/agent/install.sh`, `deploy/agent/cendele-agent.service` | `tests/blood/registration/agent/main_tests.blood`, `tests/blood/registration/hub/registration_tests.blood`, `tests/cases/PAIR-01.py`, `tests/live/PAIR-01.py` |
| [Observation reporting and admission](reporting.md) | `src/registration/sampler.blood`, `src/registration/ingest.blood`, `src/registration/contracts.blood`, `src/registration/native/agent_https.c`, `src/registration/native/hub_registration.c` | `tests/blood/registration/agent/sampler_tests.blood`, `tests/blood/registration/hub/contracts_tests.blood`, `tests/cases/PAIR-01.py`, `tests/live/PAIR-01.py` |
| [Shared wire, hook, and browser contracts](contracts.md) | `src/registration/contracts.blood`, `src/registration/registry.blood`, `src/access/registry.blood`, `src/registration/roster.blood`, `src/registration/feature.json`, `src/registration/assets/snapshot.js`, `src/registration/assets/roster.js`, `src/registration/assets/roster.css` | `tests/blood/registration/hub/contracts_tests.blood`, `tests/blood/registration/hub/registration_tests.blood`, `tests/cases/PAIR-01.py`, `tests/live/PAIR-01.py` |

See [PAIR-01 product contract](stories/pairing.md) and the [verification playbook](../../agents/verify.md) for runnable Gate 1 and Gate 2 checks.

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| One pairing code yields at most one credential under concurrency, brief `/data/hub.db` locks wait without starving unrelated snapshots or consuming replacement codes past agent timeout (even across multiple queued writers), and timeout exhaustion preserves existing credentials and recovers after lock release | Race two simultaneous `POST /api/v1/pair` requests for one code and confirm one `201` and one `401`; exercise brief write locks, queued writers plus timeout exhaustion with concurrent snapshot reads, and native agent replacement across locks exceeding one second | `tests/cases/PAIR-01.py::Registration.test_two_simultaneous_uses_have_one_winner`, `tests/cases/PAIR-01.py::Registration.test_pairing_waits_through_brief_database_lock`, `tests/cases/PAIR-01.py::NativeService.test_native_agent_replacement_handles_lock_over_one_second_and_timeout_exhaustion` |
| Unverified, wrong-host, or expired Hub certificates receive no pairing code | Run `cendele agent pair` against a TLS receiver with a wrong fingerprint, wrong host, or expired leaf and confirm zero HTTP bytes arrive | `tests/cases/PAIR-01.py::NativeService.test_agent_sends_no_http_data_before_verifying_the_issuer_and_host`, `tests/cases/PAIR-01.py::NativeService.test_agent_sends_no_http_data_to_an_expired_endpoint` |
| Codes expire at 10 minutes, accept uppercase or lowercase hex, fail uniformly, and enforce separate 5-in-60s rate limits | Advance the clock to `+599` s and `+600` s, check identical `401` replies, uppercase and mixed-case code redemption, `429` before `+660` s, unaffected admin login, and success at `+660` s | `tests/cases/PAIR-01.py::Registration.test_codes_expire_at_ten_minutes_and_attempts_reset_at_one_minute`, `tests/cases/PAIR-01.py::Registration.test_uppercase_pairing_code_redeems_cleanly` |
| Credential replacement preserves agent identity and revokes the old token | Replace a lost or active credential; confirm the same 64-hex `id` returns while the old token fails with `401` and stops the old agent with exit `1` | `tests/cases/PAIR-01.py::Registration.test_lost_reply_and_replacement_keep_identity_and_revoke_the_old_credential`, `tests/cases/PAIR-01.py::NativeService.test_three_local_agents_reconnect_with_private_state_and_real_memory` |
| Hub restart and certificate renewal preserve agent identity and credentials while restarting reporting cleanly | Restart the Hub (confirming the stored credential still opens a new session after `409` invalidates the old session and previous readings clear) and renew the certificate under the same issuer (confirming reporting resumes) | `tests/cases/PAIR-01.py::Registration.test_restart_retains_credentials_but_forgets_reports_and_sessions`, `tests/cases/PAIR-01.py::NativeService.test_three_local_agents_reconnect_with_private_state_and_real_memory` |
| Rejected reports never mutate stored readings or advance replay state | Submit `401`, cross-agent `409`, duplicate sequence or tick `409`, malformed `400` (including memory bytes or `missing_seconds` above `2^53 - 1`), version-2 `422`, and `>64 KiB` `413` reports and confirm `latest` stays unchanged while unknown fields within 64 KiB are dropped | `tests/cases/PAIR-01.py::Registration.test_rejected_reports_cannot_update_or_advance_either_machine`, `tests/blood/registration/hub/contracts_tests.blood` (`test "the report contract preserves zero and drops unknown optional fields"`, `test "memory bytes and service outage duration enforce JavaScript safe integer bounds"`) |
| Pairing secrets never leak in HTML or logs, display names are HTML-escaped, and the Add Spark pairing command always includes an explicit port (`:443` for bare HTTPS `Host` headers) | Pair a Spark whose name contains HTML metacharacters, inspect `/sparks/new`, `/`, `/sparks/{agentId}`, and Hub logs, and issue codes with bare, `:443`, and custom `Host` headers | `tests/cases/PAIR-01.py::Registration.test_only_admin_can_issue_or_cancel_and_names_are_escaped`, `tests/cases/PAIR-01.py::Registration.test_pairing_command_includes_default_https_port`, `tests/blood/registration/hub/registration_tests.blood` (`test "text stays literal in both a heading and a hidden form field"`) |
| Browser overview picks up newly paired Sparks without manual refresh, matches SSR memory formatting (including `<0.01 GiB` for tiny nonzero readings distinct from `0 GiB`), and survives certificate renewal | Open the overview in Chromium, pair three native agents, restart one across `hub.renew()`, confirm live cards, detail view, replay rejection, and replaced-issuer rejection, and inspect initial SSR HTML for tiny nonzero and zero memory readings | `tests/live/PAIR-01.py::main`, `tests/cases/PAIR-01.py::Registration.test_initial_render_distinguishes_tiny_nonzero_memory_from_zero`, `tests/blood/registration/hub/registration_tests.blood` (`test "memory displayed in GiB rounds to hundredths including a carry and measured zero"`) |
| Initial snapshot failures and subsequent disconnects emit `cendele:disconnected` once without repeating across failed retries, and recover on reconnection | Block `/api/v1/snapshot` before page load and again after recovery in Chromium and verify single event emission per outage, `"Hub disconnected"` state, and live recovery | `tests/cases/VIEW-01.py::OverviewEdgeStates.test_memory_marker_alignment_port_summary_states_and_initial_disconnect` |

## Surface

| Entry point | Authorization | Side effects | Response |
|---|---|---|---|
| `GET /sparks/new` | Admin session (`303 /login` if absent) | None | `200` HTML Add Spark form, pending codes, and credential replacement list; `503` on storage error |
| `POST /sparks/new` | Admin session, same-origin `Origin`, CSRF token | Purges expired codes; inserts pending `agents` row or attaches replacement code (`+600` s) | `200` HTML with one-time code and issuer fingerprint; `400` bad name or `replace`, `409` duplicate name or 32-entry cap, `503` error |
| `POST /sparks/cancel` | Admin session, same-origin `Origin`, CSRF token | Deletes unpaired row or clears pending replacement code | `303 /sparks/new`; `400` invalid ID, `503` error |
| `GET /sparks/{agentId}` | Admin session (`303 /login` if absent) | None | `200` HTML Spark detail shell and feature panels; `404` unknown ID, `503` error |
| `POST /api/v1/pair` | Unauthenticated; valid `Host`, absent `Origin`, 5-in-60s rate limit | Atomically consumes pending code, persists token SHA-256 `verifier`, clears `live` row and `"pair"` failures | `201` `{"id","token"}`; `401` invalid, cancelled, used, or expired code, `413` `>64 KiB`, `429` (`Retry-After: 60`), `503` error |
| `POST /api/v1/session` | `Authorization: Bearer <64-hex>`; valid `Host`, absent `Origin` | Upserts volatile `live` session (`sequence=0`, `tick=-1`) | `201` `{"generation"}`; `400` invalid JSON, `401` invalid token, `413` `>64 KiB`, `503` error |
| `POST /api/v1/reports` | `Authorization: Bearer <64-hex>`; valid `Host`, absent `Origin` | Validates and re-encodes version-1 `Observation`, updates `live`, runs `report_admitted` | `204` empty; `400` malformed or invalid, `401` invalid token, `409` `{"error":"session"}` or `{"error":"sequence"}`, `413` `>64 KiB`, `422` version `!= 1`, `503` error |
| `GET /api/v1/snapshot` | Admin session (`401` if absent) | None | `200` JSON `Snapshot` (extended by [History](../history/snapshot.md)); `503` error or 16 MiB queued budget exceeded (`Retry-After: 1`) |
| `cendele agent pair --hub URL --fingerprint HEX` | Non-root user owning `0700` `/var/lib/cendele` | Prompts for code, verifies TLS chain and pinned issuer, redeems code, atomically writes `0600` `/var/lib/cendele/agent.json` | Exit `0` paired, `1` state, TLS, or exchange error, `2` invalid CLI arguments |
| `cendele agent run` | Non-root user with `0600` `/var/lib/cendele/agent.json` | Runs 1 Hz collectors and outbound HTTPS session and report uploads | Runs continuously; exit `1` invalid state, TLS init error, or `401` revoked credential; exit `2` bad usage |
| `sudo sh deploy/agent/install.sh PATH_TO_BINARY` | Root (`id -u == 0`) | Creates `cendele` system account, `/var/lib/cendele` (`0700`), `/etc/cendele` (`0755`), installs `/usr/local/bin/cendele` and `cendele-agent.service`, reloads systemd | Exit `0` installed, `1` invalid existing `cendele` account, `2` bad usage or non-root |
| `window.cendele` | Authenticated overview (`/`), Spark detail (`/sparks/{agentId}`), or Review match (`/matches`) page | Exposes shared `snapshot`, `connected`, `lastUpdate`, `seriesValue`, and frozen `fields` registry | Browser global populated by `/assets/snapshot.js` |
| `cendele:snapshot` | Authenticated overview (`/`), Spark detail (`/sparks/{agentId}`), or Review match (`/matches`) page | Dispatched on `document` after each valid 1 Hz snapshot poll | `CustomEvent` whose `detail` holds the parsed snapshot JSON |
| `cendele:disconnected` | Authenticated overview (`/`), Spark detail (`/sparks/{agentId}`), or Review match (`/matches`) page | Dispatched on `document` when entering the disconnected state (either on initial snapshot failure or when transitioning from connected to disconnected) | `CustomEvent` with no detail; `#connection-warning` shown and `document.documentElement.dataset.connection = "disconnected"` |

## Architectural decisions

- [Bind each Spark to a permanent identity and a short-lived pairing code](../../adr/0002-agent-identity.md)
- [Re-encode admitted observations and poll snapshots over HTTP](../../adr/0300-observation-reencode-and-browser-polling.md)

## Topics

- [Pairing, credentials, and agent installation](pairing.md): One-time pairing codes, display-name rules, TLS issuer pinning, credential rotation, and native systemd installation.
- [Observation reporting and admission](reporting.md): Agent sessions, monotonic one-second sampling, observation validation, HTTP status handling, and retry backoff.
- [Shared wire, hook, and browser contracts](contracts.md): Wire structs in `contracts.blood`, agent and Hub Blood extension hooks, `window.cendele` polling, and overview roster reloads.
