# Access
[System specification](../README.md)

Read this for private Hub initialization, local issuer and certificate lifecycle, administrator sign-in, browser session cookies, and the protected page shell. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

Private Hub state under `/data` (`/data/hub.db`, `/data/issuer.key`, `/data/issuer.crt`, `/data/active.pem`, `/data/renewal.failed`), the `cendele hub` CLI (`init`, `renew`, `serve`), the local X.509 issuer and TLS 1.2+ serving certificate lifecycle, HTTPS request dispatch and security headers, administrator password verification, sign-in rate limiting, CSRF challenges, browser session cookies, the protected overview shell, the Hub runtime container (`deploy/hub/Dockerfile`, `deploy/hub/compose.yaml`, `deploy/hub/compose.release.yaml`), and the Hub release lifecycle scripts (`deploy/hub/install.sh`, `deploy/hub/install.ps1`).

## How it behaves

- [Hub trust and renewal](hub.md) initializes an empty owner-only `/data` volume once under an exclusive lock, stores one scrypt-verified administrator and a private EC P-256 issuer, opens `/data/hub.db` through `hub_open_database()` with a process-wide `1500 ms` SQLite busy-wait burst budget (reset after `100 ms` of idle event-loop time when unexhausted, or after `1500 ms` free of database contention under steady traffic) so brief contention waits while queued writers cannot stall browser polling or native pairing past their deadlines, serves TLS 1.2+ with leaf-then-issuer chaining, renews the 90-day serving certificate when 30 days or fewer remain, hot-reloads verified replacements for new connections, refuses damaged or changed-identity state, and sets `MALLOC_MMAP_THRESHOLD_=1048576` in the Hub runtime container.
- [Browser requests and sessions](sessions.md) serves `GET` and `POST` over HTTPS on port `8443`, enforces configured `Host` and `Origin` authorities, attaches `Cache-Control: no-store` and browser security headers to every response, forwards originless `POST /api/v1/` requests to [Registration](../registration/README.md), protects sign-in with CSRF challenges and 5-per-minute rate limits, maintains up to 32 twelve-hour session verifiers in SQLite, and serves the protected overview shell and `.css`/`.js` assets.
- [Release Compose and lifecycle scripts](hub.md#release-compose-and-lifecycle-scripts) deploy pull-only Hub images via `deploy/hub/compose.release.yaml`, `deploy/hub/install.sh`, and `deploy/hub/install.ps1`, verifying downloaded `compose.yaml` checksums against `SHA256SUMS`, auto-binding private IPv4/IPv6 addresses on Linux while defaulting to `0.0.0.0` on macOS and Windows, refusing re-initialization when `/data/issuer.crt` exists, reporting exact DER SHA-256 issuer fingerprints, enforcing controlled environment precedence and container image-ID verification on `upgrade`, and requiring `.cendele-hub-install` ownership verification before `uninstall` or `--purge`.

## Where to change it

| Change | Start in |
|---|---|
| CLI command dispatch (`hub init`, `hub renew`, `hub serve`) and FFI imports | `src/access/main.blood` |
| Hub Blood package manifest and native library linkage | `src/access/package.blood` |
| Cross-capability Hub extension hook definitions | `src/access/registry.blood` |
| Renewal window policy, daily check, and server event loop | `src/access/trust.blood` |
| Authority check, HTTP routing, rate limiting, and sign-in policy | `src/access/session.blood` |
| Sign-in page, top bar, empty overview, and HTML page shell | `src/access/dashboard.blood` |
| Shared dashboard stylesheet | `src/access/assets/base.css` |
| Native boundary constants and C prototypes | `src/access/native/hub.h` |
| `/data` locking, scrypt verification, SQLite state, CSRF tokens, and sessions | `src/access/native/state.c` |
| Private issuer, X.509 validation, TLS context activation, and renewal | `src/access/native/trust.c` |
| libevent HTTPS server, header checks, form parsing, and asset serving | `src/access/native/https.c` |
| Hub runtime container image and `MALLOC_MMAP_THRESHOLD_` setting | `deploy/hub/Dockerfile` |
| Hardened Compose service definition and `/data` volume mount | `deploy/hub/compose.yaml` |
| Pull-only release Compose service definition | `deploy/hub/compose.release.yaml` |
| POSIX Hub install, upgrade, and uninstall script | `deploy/hub/install.sh` |
| PowerShell Hub install, upgrade, and uninstall script | `deploy/hub/install.ps1` |

Build composition across Hub features follows [Engineering](../engineering/README.md).

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Hub trust and renewal](hub.md) | `src/access/main.blood`, `src/access/package.blood`, `src/access/trust.blood`, `src/access/native/hub.h`, `src/access/native/state.c`, `src/access/native/trust.c`, `deploy/hub/Dockerfile`, `deploy/hub/compose.yaml`, `deploy/hub/compose.release.yaml`, `deploy/hub/install.sh`, `deploy/hub/install.ps1` | `tests/blood/access/hub/trust_tests.blood`, `tests/cases/HUB-01.py`, `tests/cases/HUB-02.py`, `tests/live/HUB-02.py` |
| [Browser requests and sessions](sessions.md) | `src/access/session.blood`, `src/access/dashboard.blood`, `src/access/registry.blood`, `src/access/assets/base.css`, `src/access/native/https.c`, `src/access/native/state.c` | `tests/blood/access/hub/session_tests.blood`, `tests/cases/HUB-01.py`, `tests/live/HUB-01.py` |

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| Initialization runs once with owner-only `/data` files, sessions survive Hub restart, sign-out revokes the active session, and secrets stay out of pages and logs | Run `python scripts/check.py HUB-01` and `python scripts/live.py HUB-01` | `tests/cases/HUB-01.py` (`DashboardAccess.test_setup_restart_and_sign_out`), `tests/live/HUB-01.py` (`main`) |
| Uninitialized, incomplete, or corrupt `/data` state refuses startup without allowing repeat initialization | Run `python scripts/check.py HUB-01` | `tests/cases/HUB-01.py` (`DashboardAccess.test_incomplete_or_corrupt_installation_stays_closed`) |
| Wrong `Host` headers, foreign or missing `Origin` headers, forged CSRF tokens, wrong-host certificates, and foreign issuers are rejected | Run `python scripts/check.py HUB-01` and `python scripts/check.py HUB-02` | `tests/blood/access/hub/session_tests.blood` (`test "host must identify only the configured Hub with a valid optional port"`), `tests/cases/HUB-01.py` (`DashboardAccess.test_setup_restart_and_sign_out`), `tests/cases/HUB-02.py` (`HubTrust.test_only_the_installed_name_and_issuer_are_accepted`) |
| Five failed sign-in attempts in 60 seconds return HTTP `401` and subsequent attempts within that window return HTTP `429`, and sessions expire at 12 hours | Run `python scripts/check.py HUB-01` | `tests/cases/HUB-01.py` (`DashboardAccess.test_five_failures_per_minute_and_twelve_hour_session`) |
| On-demand, 30-day scheduled, and overdue startup renewals preserve the issuer, keep in-flight connections and browser sessions working, and persist across restart | Run `python scripts/check.py HUB-02` and `python scripts/live.py HUB-02` | `tests/blood/access/hub/trust_tests.blood` (`test "renew at the start of the final thirty days"`), `tests/cases/HUB-02.py` (`HubTrust.test_manual_renewal_keeps_issuer_and_existing_connection`, `HubTrust.test_daily_check_renews_at_thirty_days_remaining`, `HubTrust.test_startup_renews_an_overdue_certificate`), `tests/live/HUB-02.py` (`main`) |
| Failed renewal warns in logs and on the overview while keeping the valid certificate; an expired certificate or replaced issuer stops verified connections before credentials are sent | Run `python scripts/check.py HUB-02` and `python scripts/live.py HUB-02` | `tests/cases/HUB-02.py` (`HubTrust.test_failed_renewal_warns_and_preserves_a_valid_certificate`, `HubTrust.test_expired_endpoint_fails_tls_without_sending_credentials`), `tests/live/HUB-02.py` (`main`) |
| Brief concurrent `/data/hub.db` locks wait up to the `1500 ms` busy budget instead of failing renewal, session checks, sign-in, or Hub startup, and return HTTP `503` with recovery after exhaustion (including under steady traffic) | Run `python scripts/check.py HUB-02` | `tests/cases/HUB-02.py` (`HubTrust.test_concurrent_database_lock_waits_for_renewal_login_and_startup`, `HubTrust.test_busy_budget_recovers_under_steady_traffic_after_exhaustion`) |
| Release Hub installers verify `SHA256SUMS` from a resolved single release tag, reject unmarked conflicting directories and non-private Linux bindings unless explicitly authorized, compute exact DER issuer fingerprints, persist `COMPOSE_PROJECT_NAME` in `.env`, verify upgraded container image IDs while preserving `/data`, and purge only the verified state volume and managed files without touching extra or foreign volumes | Run `python scripts/check.py INST-01` and `python scripts/live.py INST-01` | `tests/cases/INST-01.py` (`HubInstallLifecycle.test_release_compose_and_posix_installer`, `HubInstallLifecycle.test_windows_installer_lifecycle`), `tests/live/INST-01.py` (`main`) |

## Surface

| Entry point | Authorization | Side effects | Response |
|---|---|---|---|
| `cendele hub init --name HOST` | Local container console with empty owner-only `/data` | Prompts for password (`12`–`256` bytes); creates `/data/issuer.key`, `/data/issuer.crt`, `/data/hub.db`, and initial `/data/active.pem` | Exit `0` printing `/data/issuer.crt` and issuer SHA-256 hex digest; exit `1` on invalid input or storage; exit `2` on usage error |
| `cendele hub serve` | Local container console with validated `/data` state | Opens `/data/hub.db` and TLS identity; renews overdue certificate; starts feature hooks and HTTPS listener on port `8443`; reloads `/data/active.pem` changes and ticks features every `1 s` | Runs continuously; exit `1` on invalid state, startup failure, invalid certificate reload, or loop exit |
| `cendele hub renew` | Local container console with validated `/data` state | Stages, validates, and atomically replaces `/data/active.pem`; removes `/data/renewal.failed` on success or creates it on failure | Exit `0` on renewal; exit `1` on invalid state or renewal failure |
| `GET /login` | Public (valid `Host`) | Issues or reuses `__Host-cendele-login` (`600 s`) challenge cookie | `200 text/html` sign-in form with hidden CSRF token; `503` if challenge issuance fails |
| `GET /assets/base.css` | Public (valid `Host`) | None | `200 text/css` stylesheet from `/app/assets/base.css`; `404` if unavailable |
| `POST /login` | Public (valid `Host`, same-origin `Origin`, form body, `__Host-cendele-login` CSRF match) | Prunes expired failures; records failure or clears peer failures and stores one `12 h` session verifier (cap `32`), setting `__Host-cendele` and expiring `__Host-cendele-login` | `303 /` on success; `401` login page on bad password; `403` on bad origin, form, or CSRF; `429` with `Retry-After: 60` after 5 failures in `60 s`; `503` on error |
| `GET /logout` | Administrator session (`__Host-cendele`) | None | `405 text/plain` directing caller to the sign-out form; `303 /login` if unauthenticated |
| `POST /logout` | Administrator session (`__Host-cendele`), same-origin `Origin`, form body, session CSRF match | Deletes session verifier from `/data/hub.db` and expires `__Host-cendele` | `303 /login` on revocation; `401` if unauthenticated; `403` on bad origin, form, or CSRF; `503` on storage error |
| `GET /` | Administrator session (`__Host-cendele`) | None | `200 text/html` overview page with top bar, renewal-failure alert when flagged, and feature panels (or empty-cluster view); `303 /login` if unauthenticated |
| `GET /assets/{file}` | Administrator session (`__Host-cendele`) | None | `200 text/css` or `text/javascript` for flat `.css`/`.js` regular files under `/app/assets/`; `404` otherwise; `303 /login` if unauthenticated |
| `deploy/hub/install.sh [install\|upgrade\|uninstall]` | Local POSIX host with Docker Compose v2 | Verifies downloaded `compose.yaml` against `SHA256SUMS`, writes `0600` `.env` and `.cendele-hub-install`, runs `hub init` on an uninitialized volume, exports `cendele.crt`, recreates `hub` with verified image ID on `upgrade`, or stops/purges only owned managed files and `<project>_state` volume on `uninstall` | Exit `0` printing Hub URL, `cendele.crt` path, and lowercase DER SHA-256 fingerprint (or upgrade/uninstall result); exit `1` on checksum, ownership, symlink, state, or Docker failure; exit `2` on usage or bind-policy error |
| `deploy/hub/install.ps1 [-Action install\|upgrade\|uninstall]` | Local Windows host (PowerShell 5.1 or 7+) with Docker Compose v2 | Verifies downloaded `compose.yaml` against `SHA256SUMS`, writes UTF-8 (no BOM) `.env` and `.cendele-hub-install`, runs `hub init` on an uninitialized volume, exports `cendele.crt` with `X509Certificate2.RawData` DER SHA-256 output, recreates `hub` with verified image ID on `upgrade`, or stops/purges only owned managed files and `<project>_state` volume on `uninstall` | Exit `0` on success; exit `1` on checksum, ownership, reparse-point, state, or Docker failure; exit `2` on usage or bind-policy error |

Authenticated routes outside this table dispatch through `admin_request()` to [Registration](../registration/README.md) and [Membership](../membership/README.md); originless `POST /api/v1/` requests dispatch through `agent_request()` to [Registration](../registration/README.md).

## Architectural decisions

- [Keep a local issuer and one administrator](../../adr/0001-local-hub-trust.md)
- [Isolate Hub scrypt password memory from heap reuse](../../adr/0200-hub-scrypt-mmap-threshold.md)
- [Release packaging and distribution (ADR 1102)](../engineering/README.md#architectural-decisions)

## Topics

- [Hub trust and renewal](hub.md): `/data` volume initialization, private issuer, TLS 1.2+ serving certificates, renewal and reload, Hub container runtime configuration, and release lifecycle scripts.
- [Browser requests and sessions](sessions.md): HTTPS listener dispatch, authority and origin validation, sign-in rate limits, CSRF challenges, and session cookies.
