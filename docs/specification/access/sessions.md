# Browser requests and sessions
[Access](README.md) · [System specification](../README.md)

Read this for the Hub HTTPS listener, header and authority validation, originless agent API pass-through, administrator sign-in challenges and rate limits, session cookies, CSRF validation, and protected overview and asset serving. For `/data` volume state, TLS certificates, and renewal see [Hub trust and renewal](hub.md).

## Request dispatch and security headers

`src/access/native/https.c` terminates HTTPS through libevent and OpenSSL, and `src/access/session.blood` enforces authority, origin, authentication, and CSRF policy on every request:

1. `hub_start()` ignores `SIGPIPE`, configures an `evhttp` server on TCP port `8443` (binding `::` with fallback to `0.0.0.0`) allowing only `GET` and `POST`, wraps accepted sockets with `bufferevent_openssl_socket_new()` against `identity.context`, and attaches a `1 s` persistent timer.
2. `incoming()` adds four headers unconditionally to every Hub response regardless of route or status code: `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, and `Content-Security-Policy: default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'`.
3. `incoming()` replies HTTP `403` before Blood routing when the request URI does not begin with `/` or fails URI parsing, or when any of `Origin`, `Host`, `Cookie`, `Content-Type`, or `Authorization` appears more than once, is empty, exceeds its byte cap, or contains bytes outside printable ASCII (`32`–`126`).
4. In `serve()` (`src/access/trust.blood`), if `Hub.now() >= Hub.expires()`, the Hub replies HTTP `503` (`Certificate expired.`). Otherwise `route()` checks `allowed_authority(name, host)` (`host` equals `identity.authority` or `$name:<port>` where `<port>` is `1`–`65535` with no leading zero) and requires any present `Origin` header to equal `https://$host`; mismatches receive HTTP `403` (`Unknown origin.`).
5. A `POST` with an empty `Origin` header whose path starts with `/api/v1/` is passed to `agent_request(path)` (`src/access/registry.blood`), which [Registration](../registration/README.md) handles for pairing, agent sessions, and observations. Any remaining `POST` with an empty `Origin` receives HTTP `403` (`Missing origin.`).
6. `GET /assets/base.css` serves `/app/assets/base.css` (`200 text/css`, or `404` when absent) without authentication. `GET /login` and `POST /login` proceed unauthenticated to `login_page()` and `sign_in()`.
7. All other routes require `Hub.valid_session()`. Unauthenticated `POST` requests and unauthenticated requests whose path starts with `/api/` receive HTTP `401` (`Sign in required.`); all other unauthenticated `GET` requests receive HTTP `303` with `Location: /login`.
8. Every authenticated `POST` requires `Hub.form()` (`Content-Type: application/x-www-form-urlencoded` with optional parameters, `1`–`8192` byte body, no NUL bytes, valid non-`%00` percent-escapes, and unique field names) and `!Hub.forged(false)` (submitted `csrf` matches `SHA-256(session_cookie)` via `CRYPTO_memcmp()`); failures receive HTTP `403`. `send_response()` clears every parsed form value with `OPENSSL_cleanse()` before freeing the request.
9. Authenticated routes dispatch in order:
   - `GET /logout` returns HTTP `405` (`Use the sign-out form.`).
   - `POST /logout` calls `Hub.revoke_session()`, deleting the session verifier from `/data/hub.db`, expiring `__Host-cendele` (`Max-Age=0`), and returning HTTP `303` to `/login` (or `503` on database failure).
   - `GET /` renders `dashboard()` (`src/access/dashboard.blood`), including `top_bar(csrf)` (brand link and `POST /logout` CSRF form), a renewal-failure alert when `warning || Hub.renewal_failed()` is true, and `overview_panels(csrf)` (falling back to the empty-cluster view `"No Sparks connected"` when no panel hook returns markup).
   - `GET /assets/{file}` calls `Hub.asset()`, rejecting any `/` separator or any extension other than `.css` (`text/css`) or `.js` (`text/javascript`), opening `/app/assets/{file}` with `O_RDONLY | O_NOFOLLOW`, requiring a regular file (`S_ISREG`), and returning `200` (or `404` otherwise).
   - Remaining authenticated paths delegate to `admin_request(path, csrf)` (implemented by [Registration](../registration/README.md) and [Membership](../membership/README.md)); unhandled paths return HTTP `404` (`Not found.`).
   - For HTTP `200` responses on `/api/v1/snapshot`, `hub_reply()` enforces the `16 MiB` in-flight snapshot budget (`503` with `Retry-After: 1` when exceeded); see [Snapshot delivery](../history/snapshot.md).

## Administrator sign-in, rate limiting, and sessions

`login_page()` (`src/access/dashboard.blood`), `sign_in()` and `limited()` (`src/access/session.blood`), and the session functions in `src/access/native/state.c` govern authentication:

1. `GET /login` calls `hub_issue_challenge()`, reusing an existing valid `__Host-cendele-login` cookie or generating `32` random bytes encoded as `64` lowercase hex characters and setting `__Host-cendele-login=<hex>; Path=/; Max-Age=600; Secure; HttpOnly; SameSite=Strict`. The hidden `csrf` form input carries the lowercase hex `SHA-256` of that `64`-character cookie token.
2. `POST /login` validates `Hub.form()` and `!Hub.forged(true)` against `__Host-cendele-login`; failures receive HTTP `403`.
3. `limited("login")` counts rows in the `failures` table of `/data/hub.db` for `(client_address(), "login")` with `occurred > hub_now() - 60`. When the count is `< 0` or `>= 5`, `sign_in()` sets `Retry-After: 60` and returns HTTP `429` with the sign-in page (`Too many attempts. Try again in one minute.`).
4. `hub_verify()` reads `form.password` (returning `0` without derivation if absent or longer than `256` bytes), runs `EVP_PBE_scrypt` against `administrator.salt`, compares the `32`-byte result against `administrator.verifier` with `CRYPTO_memcmp()`, and cleanses the derived buffer.
5. `hub_record("login", success)` deletes expired `failures` rows (`occurred <= hub_now() - 60`), then inserts `(peer, "login", hub_now())` on failure or deletes all rows for `(peer, "login")` on success so a valid sign-in clears that peer's failure streak. Derivation or database errors return HTTP `503`; an invalid password returns HTTP `401` with the sign-in page.
6. On valid credentials, `hub_create_session(43200, 32)` generates a `64`-hex random token and computes the `32`-byte session verifier `SHA-256(0x01 || token)` (prefix byte `0x01` followed by the `64` ASCII hex characters, domain-separating the stored verifier from the unprefixed `SHA-256(token)` CSRF token). Inside `BEGIN IMMEDIATE`, it deletes expired rows (`expires <= hub_now()`) and prunes excess rows so at most `31` newest sessions remain before inserting `(verifier, hub_now() + 43200)`, keeping at most `32` verifiers. It sets `__Host-cendele=<token>; Path=/; Max-Age=43200; Secure; HttpOnly; SameSite=Strict`, expires `__Host-cendele-login` (`Max-Age=0`), and redirects HTTP `303` to `/`.
7. On each authenticated request, `hub_valid_session()` parses a single `64`-hex `__Host-cendele` cookie (`cookie_value()` rejects duplicates or malformed tokens), checks `SELECT 1 FROM sessions WHERE verifier=? AND expires>?` against `SHA-256(0x01 || token)` and `hub_now()`, and derives the session's `csrf` token (`SHA-256(token)`). Session verifiers in `/data/hub.db` survive Hub restarts until `expires` or `POST /logout`.

## Limits

- Listener port and HTTP methods: TCP `8443` (`::`, fallback `0.0.0.0`), `GET` and `POST` only (`src/access/native/https.c`).
- Connection timeout: `10 s` (`evhttp_set_timeout`) (`src/access/native/https.c`).
- Maximum total HTTP headers: `16 KiB` (`16384` bytes); maximum request body: `64 KiB` (`65536` bytes) (`src/access/native/https.c`).
- Per-header limits (single occurrence, printable ASCII `32`–`126`): `Host` `272` B, `Origin` `288` B, `Content-Type` `256` B, `Authorization` `4096` B, `Cookie` `8192` B (`src/access/native/https.c`).
- Request path read buffer: `2048` B; custom response header limits: name `127` B (no `\r`, `\n`, `:`) and value `2048` B (no `\r`, `\n`) (`src/access/session.blood`, `src/access/native/https.c`).
- URL-encoded form body: `1`–`8192` bytes, unique field keys, no NUL bytes or `%00` (`src/access/native/https.c`).
- Login challenge cookie (`__Host-cendele-login`): `600 s` `Max-Age`, `64` lowercase hex characters (`src/access/native/state.c`).
- Sign-in rate limit: `5` failed attempts within `60 s` per peer address and operation (`429`, `Retry-After: 60`), cleared on successful sign-in (`src/access/session.blood`, `src/access/native/state.c`).
- Session cookie (`__Host-cendele`): `12 h` (`43200 s`) `Max-Age`, `64` lowercase hex characters, maximum `32` stored verifiers (`SHA-256(0x01 || token)`) in `/data/hub.db` (`src/access/session.blood`, `src/access/native/state.c`).
- Static assets: flat `.css` and `.js` regular files under `/app/assets/` (relative name up to `243` bytes, no `/` or symlinks) (`src/access/native/https.c`).

## Decision

[Keep a local issuer and one administrator](../../adr/0001-local-hub-trust.md)
