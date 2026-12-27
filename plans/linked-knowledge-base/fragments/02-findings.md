# T02 Findings fragment · Access

## Code defects

### `src/access/native/state.c:175` — Missing `sqlite3_busy_timeout()` on `/data/hub.db`

- **Location:** `src/access/native/state.c:175` (`hub_open()`)
- **Effect:** `/data/hub.db` is opened with SQLite's default `0 ms` busy timeout. Concurrent database access between `cendele hub serve` (`hub_record()`, `hub_create_session()`, `hub_revoke_session()`, plus the separate SQLite handles opened by `src/registration/native/hub_registration.c:23` and `src/membership/native/membership.c:28`) and an on-demand `cendele hub renew` process can immediately fail with `SQLITE_BUSY` instead of waiting for a transient lock to clear, causing `cendele hub renew` to exit `1` or HTTP handlers to return `503`.
- **Evidence:** `src/access/native/state.c:175` executes `sqlite3_open_v2(HUB_DB, &database, SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOFOLLOW, NULL)` and no file under `src/access/native/` calls `sqlite3_busy_timeout()`.

## Test-coverage gaps

1. **Rate-limit headers, streak reset, and session capacity:** `tests/cases/HUB-01.py` (`DashboardAccess.test_five_failures_per_minute_and_twelve_hour_session`) asserts HTTP `429` after five failures in `60 s`, but does not verify the `Retry-After: 60` header (`src/access/session.blood:78`), clearing a peer's failure rows on a successful login before the window expires (`src/access/native/state.c:218`), or pruning oldest verifiers past the `32`-session cap (`src/access/native/state.c:262-265`).
2. **Universal security headers and asset filtering:** `tests/cases/HUB-01.py` asserts `Cache-Control: no-store` on `GET /`, but no test verifies `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, and `Content-Security-Policy` on `/login`, `/assets/base.css`, and error responses (`src/access/native/https.c:54-57`), nor `GET /assets/{file}` `.css`/`.js` extension and `/` path-traversal filtering (`src/access/native/https.c:258-261`).
3. **Expired-certificate HTTP `503` and live `hub_reload()` failure exit:** `tests/cases/HUB-02.py` (`HubTrust.test_expired_endpoint_fails_tls_without_sending_credentials`) proves verified TLS clients reject an expired certificate at handshake time, but no test exercises the HTTP `503` (`Certificate expired.`) guard (`src/access/trust.blood:24-25`) or the `hub_reload()` exit-`1` path (`src/access/trust.blood:31-34`) when `/data/active.pem` becomes missing or invalid while `hub serve` is running.
