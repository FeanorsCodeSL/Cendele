# Pairing, credentials, and agent installation
[Registration](README.md) · [System specification](../README.md)

Read this for issuing and cancelling one-time pairing codes, display-name validation, TLS issuer-fingerprint verification, agent credential storage and rotation, and native systemd installation.

## Issue and cancel pairing codes

1. `GET /sparks/new` renders `add_spark` in `src/registration/roster.blood`, listing the Add Spark form, active pending codes with cancel forms, and paired Sparks with `Replace credential` forms. Pending pairing codes themselves are never displayed again after creation.
2. `POST /sparks/new` requires an authenticated administrator session, matching `Origin`, and valid CSRF token (enforced by `src/access/session.blood`, see [Browser requests and sessions](../access/sessions.md)). `issue_pairing_code` in `src/registration/pairing.blood` reads `form.name` (maximum raw read 1,024 bytes), trims surrounding whitespace, and reads optional `form.replace` (maximum 8,192 bytes; empty or 64 lowercase hex characters).
3. `valid_display_name` in `src/registration/pairing.blood` rejects any Unicode character with code point `< 32` or in `127..159` and requires `1..96` characters after trimming. Invalid `name` or `replace` values return HTTP `400` on `/sparks/new`.
4. `issue_pairing_code` generates a 32-lowercase-hex pairing code via `hub_random_hex` (`RAND_bytes` in `src/registration/native/hub_registration.c`) and calls `hub_reserve_pairing` with expiry `Hub.now() + 600`.
5. `hub_registration_open` opens `/data/hub.db` through `hub_open_database()` ([Hub trust and renewal](../access/hub.md#limits)) so concurrent database locks wait up to the shared SQLite busy timeout. `hub_reserve_pairing` purges expired pending rows first (`hub_clear_pairings`), hashes the 32-hex code with SHA-256 into `agents.pending`, and stores it in `/data/hub.db`:
   - For a new Spark (`replace` empty), it generates a 64-lowercase-hex `id` and inserts into `agents` only while `(SELECT count(*) FROM agents) < 32` and `name` is unique under SQLite `COLLATE NOCASE`.
   - For credential rotation (`replace` set), it updates `pending` and `expires` on the existing row where `id`, `name`, and `verifier IS NOT NULL` all match, leaving the current `verifier` active until redemption.
6. When no row is inserted or updated (duplicate `NOCASE` name, 32-entry cap reached including pending codes, or mismatched `replace` target), `POST /sparks/new` returns HTTP `409`. Storage or randomness errors return `503`.
7. On success, `show_pairing_code` returns HTTP `200` with `#pair-code` (the 32-hex code), `#fingerprint` (the Hub's 64-hex SHA-256 issuer digest), a command line `cendele agent pair --hub https://$host --fingerprint $fingerprint`, and a cancel form. When the HTTP `Host` header equals the bare configured authority (`field("name", 256)`, such as on standard HTTPS port `443`), `show_pairing_code` appends `:443` so the rendered command always includes an explicit `:PORT` accepted by `hub_url`. `escape_text` escapes `&`, `<`, `>`, `"`, and `'` in every rendered name and hidden field.
8. `start_registration` purges expired pairings at startup, and `tick_features` calls `expire_pairings` every second. `POST /sparks/cancel` validates `form.id` as 64 lowercase hex characters (`400` otherwise), calls `hub_clear_pairings(id)` (`503` on failure) to delete an unpaired row or clear a pending replacement code while keeping a paired Spark, and redirects `303` to `/sparks/new`.

## Verify the Hub and redeem a code

1. `cendele agent pair --hub URL --fingerprint HEX` in `src/registration/main.blood` requires those exact six arguments in order; any other invocation exits `2`. `hub_url` requires a bare `https://HOST:PORT` authority (length `9..270`, characters restricted to ASCII alphanumerics and `- . : [ ]`, explicit port `1..65535` without leading zero; paths, queries, userinfo, and bare hosts without `:PORT` exit `2`). `hex_string` requires a 64-hex `--fingerprint` (exits `2` otherwise).
2. `agent_open_state(true)` in `src/registration/native/agent_state.c` sets `umask(0077)`, refuses `geteuid() == 0`, opens `/var/lib/cendele` with `O_DIRECTORY | O_RDONLY | O_CLOEXEC | O_NOFOLLOW`, requires ownership by `geteuid()`, mode `0700`, write permission (`W_OK`), and a non-blocking exclusive `flock`. `agent_connect` initializes libcurl with the 32-byte decoded fingerprint `pin`. Failures exit `1`.
3. `agent_prompt` reads up to 32 bytes without echo on a TTY (`EVP_read_pw_string` with `"Pairing code: "` and `OPENSSL_cleanse`) or reads one line up to `\n`/`\r` from piped stdin. `main.blood` checks `hex_string(code, 32)` (which accepts uppercase and lowercase hex; failure exits `1` before any connection).
4. `agent_connect` in `src/registration/native/agent_https.c` requires libcurl's SSL backend string to begin with `"OpenSSL/"`, restricts `CURLOPT_PROTOCOLS_STR` to `"https"`, disables proxies (`CURLOPT_PROXY = ""`), redirects (`CURLOPT_FOLLOWLOCATION = 0`), URL usernames (`CURLOPT_DISALLOW_USERNAME_IN_URL = 1`), signals (`CURLOPT_NOSIGNAL = 1`), SSL session caching (`CURLOPT_SSL_SESSIONID_CACHE = 0`), and default CA bundles (`CURLOPT_CAINFO = NULL`, `CURLOPT_CAPATH = NULL`), enables peer and hostname verification (`CURLOPT_SSL_VERIFYPEER = 1`, `CURLOPT_SSL_VERIFYHOST = 2`), and registers `configure_tls`.
5. During the TLS handshake, `configure_tls` installs an empty `X509_STORE` and callback `verify_issuer`. `verify_issuer` selects the final certificate in the peer's untrusted chain as `issuer` and the leaf certificate via `X509_STORE_CTX_get0_cert`, computes the SHA-256 digest of `issuer`, compares it to `pin` with `CRYPTO_memcmp`, adds `issuer` to the private store, verifies the chain with `X509_verify_cert(chain) == 1`, requires the verified chain length to equal `2`, and records the earlier of the leaf and issuer `notAfter` timestamps in `expires`. Any mismatch, wrong host, expired certificate, or unexpected chain aborts the handshake before any HTTP bytes leave the Spark and returns `-1` (CLI exits `1`).
6. Over the verified connection, `agent_post` sends `POST <hub>/api/v1/pair` with `Content-Type: application/json`, suppressed `Expect:`, body `{"code":"<32-hex>"}`, and a `4000` ms timeout (above the Hub's `1500` ms SQLite busy timeout so a busy Hub returns HTTP `503` without consuming the code before the agent gives up).
7. On the Hub, `src/access/session.blood` dispatches `POST /api/v1/*` to `agent_request` only when `Host` matches the configured authority and the `Origin` header is absent (cross-origin `Origin` returns `403`).
8. `pair_agent` in `src/registration/pairing.blood` enforces `limited("pair")` (five failed `"pair"` attempts from the client address within the preceding 60 seconds, sharing the `failures` table in [Browser requests and sessions](../access/sessions.md) independently of `"login"`). When throttled, it responds `429` with `Retry-After: 60`.
9. `pair_agent` reads up to 65,536 bytes of body, decodes `PairRequest`, generates a 64-lowercase-hex random `token`, and—when `request.code` passes `is_hex(code, 32)` (lowercase hex only)—calls `hub_consume_pairing`. Because `main.blood` accepts uppercase hex while `pairing.blood` requires lowercase hex, uppercase codes fail with `401` and count against the `"pair"` rate limit.
10. Inside `BEGIN IMMEDIATE`, `hub_consume_pairing` SHA-256 hashes both `code` and `token`, runs `UPDATE agents SET verifier=?, pending=NULL, expires=NULL WHERE pending=? AND expires>? RETURNING id`, and on a match deletes any existing `live` row for that `id` and deletes `"pair"` failure rows for the peer address before committing.
11. Invalid, cancelled, used, or expired (`now >= expires`) codes record a `"pair"` failure and return the identical `401` body `"Invalid pairing code."`. Storage or RNG failures return `503`. Success returns `201` `application/json` with `{"id":"<64-hex>","token":"<64-hex>"}`.

## Store credentials and rotate keys

1. After receiving `201`, `pair` validates that `id` and `token` are 64 hex characters and calls `agent_store` in `src/registration/native/agent_state.c` to write `{"hub","fingerprint","id","token"}`.
2. `agent_store` creates a temporary file `/var/lib/cendele/.agent-XXXXXX` with `mkstemp` under `umask(0077)` (mode `0600`), writes the JSON payload, calls `fsync` on the file, closes it, atomically replaces `/var/lib/cendele/agent.json` via `renameat`, and calls `fsync` on the directory.
3. On subsequent runs, `agent_load` opens `agent.json` with `O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK` and accepts it only if it is a regular file with link count `1`, owned by `geteuid()`, mode `0600`, and size `1..1024` bytes.
4. When a pairing reply is lost or a credential needs replacement, the administrator issues a replacement code via `POST /sparks/new` with `form.replace` set to the Spark's `id`. Redeeming the replacement code overwrites `agents.verifier` with the new token's SHA-256 hash, preserves the permanent `id`, deletes the old volatile `live` session row, and causes the replaced bearer token to fail with `401`.

## Install the native agent service

1. `sudo sh deploy/agent/install.sh PATH_TO_BINARY` requires `id -u == 0` and one existing binary path (exits `2` otherwise).
2. The script creates system user and group `cendele` with home `/var/lib/cendele`, `--no-create-home`, and shell `/usr/sbin/nologin` if absent; if `cendele` exists, it verifies non-root UID, sole group `cendele`, and exact home and shell (exits `1` otherwise).
3. It verifies `/var/lib/cendele` and `/etc/cendele` are not symlinks, creates `/var/lib/cendele` (`0700 cendele:cendele`) and `/etc/cendele` (`0755 root:root`), installs `/usr/local/bin/cendele` (`0755 root:root`) and `/etc/systemd/system/cendele-agent.service` (`0644 root:root`), and runs `systemctl daemon-reload` when `/run/systemd/system` exists.
4. `deploy/agent/cendele-agent.service` runs `/usr/local/bin/cendele agent run` as `cendele:cendele` (`Type=exec`, `UMask=0077`, `LimitCORE=0`, `Restart=on-failure`, `RestartPreventExitStatus=1 2`, `RestartSec=4s`), drops all capabilities (`NoNewPrivileges=yes`, empty `CapabilityBoundingSet` and `AmbientCapabilities`), mounts `/proc` and `/var/lib/cendele` read-only under `ProtectSystem=strict`, blocks container runtime sockets (`InaccessiblePaths=-/run/docker.sock -/run/containerd -/run/podman`), restricts address families to `AF_UNIX AF_INET AF_INET6 AF_NETLINK`, and blocks `listen`, `accept`, and `accept4` via `SystemCallFilter`.

## Limits

- Roster size: at most 32 rows in `agents` (paired Sparks plus pending codes).
- Display name: raw form field max 1,024 bytes; trimmed length `1..96` characters; control code points `< 32` and `127..159` rejected; unique under `COLLATE NOCASE`.
- Pairing code: 32 lowercase hex characters on the Hub; expires strictly at `now >= expires` (`+600` s).
- Agent ID, bearer token, and issuer fingerprint: 64 hex characters (32 decoded bytes); Hub persists only SHA-256 digests (`verifier`, `pending`).
- Hub URL: `https://HOST:PORT`, length `9..270`, port `1..65535`.
- TLS chain: verified chain length must equal `2` (leaf plus pinned issuer).
- Pairing request body cap: 64 KiB (`65536` bytes, enforced by libevent with `413`); agent response buffer: 4,096 bytes; `agent.json` cap: 1,024 bytes; pairing POST timeout: `4000` ms (`agent_post` cap `4000` ms).
- Pairing rate limit: 5 failures in 60 seconds per client address (`429`, `Retry-After: 60`), separate from administrator `"login"`.

## Decision

[Bind each Spark to a permanent identity and a short-lived pairing code](../../adr/0002-agent-identity.md)
