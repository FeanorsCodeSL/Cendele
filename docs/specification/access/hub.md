# Hub trust and renewal
[Access](README.md) · [System specification](../README.md)

Read this for Hub `/data` volume initialization, the private X.509 issuer, TLS 1.2+ serving certificate validation, automatic and manual renewal, live context reload, and the Hub runtime container configuration. For installation commands see [README.md](../../../README.md); for HTTPS request handling and browser sessions see [Browser requests and sessions](sessions.md).

## Volume initialization

`cendele hub init --name HOST` (`src/access/main.blood`) calls `hub_initialize()` (`src/access/native/state.c`) to initialize an empty Hub volume once:

1. `configure_name()` validates `HOST` (`1`–`253` bytes, no NUL bytes, lowercased into `identity.name`) as a DNS name (dot-separated labels of `1`–`63` ASCII alphanumeric or internal hyphen characters with at least one letter), an IPv4 address, or a canonicalized IPv6 address (wrapped in `[...]` for `identity.authority`).
2. `storage_ready()` sets `umask(077)` and verifies that `/data` is a directory (`lstat`), owned by the service EUID (`10500` in `deploy/hub/Dockerfile`), with no group or other permission bits (`mode & 077 == 0`).
3. `hub_initialize()` opens `/data`, acquires a non-blocking exclusive `flock(LOCK_EX | LOCK_NB)`, and verifies that `/data` contains only `.` and `..`.
4. `set_password()` prompts on stderr (suppressing terminal echo when stdin is a TTY), reads one `12`–`256` byte password line from stdin, generates a `16`-byte random salt via `RAND_bytes()`, derives a `32`-byte verifier with `EVP_PBE_scrypt` (`N = 32768`, `r = 8`, `p = 3`, `64 MiB` limit), and clears the plaintext buffer with `OPENSSL_cleanse()`.
5. `create_issuer()` (`src/access/native/trust.c`) generates an EC `prime256v1` key pair and self-signed X.509 v3 certificate (`CN=Cendele Private Issuer`, `128`-bit random serial, `3650`-day validity, `critical,CA:TRUE,pathlen:0`, `critical,keyCertSign,cRLSign`, `subjectKeyIdentifier=hash`, SHA-256 signature), computes its lowercase hex SHA-256 DER digest, and writes `/data/issuer.key` and `/data/issuer.crt` exclusively (`fopen(..., "wx")`, flushed and `fsync`ed).
6. `create_database()` creates `/data/hub.db` through `hub_open_database()` (`SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_NOFOLLOW`, shared `1500 ms` busy-wait budget) with `STRICT` tables `administrator`, `sessions`, and `failures`, inserting the `Administrator` struct (`salt`, `verifier`, `name`, `fingerprint`) together with its SHA-256 integrity digest.
7. After releasing the directory lock, `hub_initialize()` calls `hub_renew()` to publish the initial 90-day serving certificate `/data/active.pem` and prints `/data/issuer.crt` and the issuer SHA-256 digest to stdout. Any failure exits `1`.

## State validation and TLS identity

`cendele hub serve` and `cendele hub renew` open persisted state through `hub_open()` (`src/access/native/state.c`) and `load_trust()` (`src/access/native/trust.c`):

1. `hub_open()` checks `storage_ready()` and `secure_file("/data/hub.db")` (regular file via `lstat`, owner EUID, `st_nlink == 1`, `mode & 077 == 0`), opens `/data/hub.db` through `hub_open_database()` (`SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOFOLLOW`, shared `1500 ms` busy-wait budget), verifies `PRAGMA integrity_check(1)` returns `ok`, and validates the `sessions` and `failures` table schemas.
2. `hub_open()` loads row `id = 1` from `administrator`, verifies its SHA-256 digest with `CRYPTO_memcmp()`, validates the stored host name via `configure_name()`, restores `identity.fingerprint`, and calls `load_trust()`. Any error exits `1`.
3. `read_issuer()` verifies `secure_file()` on `/data/issuer.crt` and `/data/issuer.key`, parses one certificate and one private key with no trailing non-whitespace data, checks that the issuer DER SHA-256 matches `identity.fingerprint`, confirms `hub_now()` lies strictly between `notBefore` and `notAfter`, and verifies key match (`X509_check_private_key`) and self-signature (`X509_verify`).
4. `activate()` verifies `secure_file()` on `/data/active.pem`, parses one leaf certificate and one private key with no trailing data, constructs an OpenSSL `SSL_CTX` enforcing `TLS1_2_VERSION` minimum, checks key ownership, attaches `/data/issuer.crt` via `SSL_CTX_add1_chain_cert()` so TLS handshakes present the leaf followed by the issuer, and validates the leaf with `verify_leaf()`.
5. `verify_leaf()` requires `notBefore < hub_now()`, exact SAN matching against `identity.name` (`X509_check_ip_asc` for IPv4/IPv6; `X509_check_host` with `X509_CHECK_FLAG_NEVER_CHECK_SUBJECT | X509_CHECK_FLAG_NO_WILDCARDS` for DNS), and valid chain verification against the issuer for `X509_PURPOSE_SSL_SERVER`. Staged renewals reject an already-expired leaf; loading an existing `/data/active.pem` validates an expired leaf at `expiry - 1` so startup can attempt renewal while verified TLS clients still reject an expired leaf during handshake and `serve()` responds HTTP `503` (`Certificate expired.`) if a request reaches dispatch with `Hub.now() >= Hub.expires()`.

## Certificate renewal and hot reload

`src/access/trust.blood` drives automatic renewal and live reload, and `src/access/native/trust.c` performs atomic publication:

1. `renewal_due(expires, now)` returns `true` when `expires - now <= 30 * 86400` (`30` days or fewer remaining on a `90`-day serving certificate).
2. At `cendele hub serve` startup, `check_certificate()` calls `Hub.renew()` when `renewal_due()` is true. Every `86400` seconds (or when `Hub.now() < last_check`), the 1-second loop tick repeats `check_certificate()`; on other ticks, `!renewal_due()` clears the in-memory failure flag.
3. `hub_renew()` calls `publish_certificate()`, which acquires a blocking exclusive `flock(LOCK_EX)` on `/data`, validates the issuer with `read_issuer()`, generates a fresh EC `prime256v1` key and `90`-day X.509 v3 serving certificate (`CN=Cendele Hub`, `critical,CA:FALSE`, `critical,digitalSignature`, `subjectKeyIdentifier=hash`, `authorityKeyIdentifier=keyid:always`, `subjectAltName=IP:<name>` or `DNS:<name>`, `extendedKeyUsage=serverAuth`), writes the leaf and key to `/data/.certificate-XXXXXX` (`mkstemp`, flushed and `fsync`ed), validates and atomically renames the staged file onto `/data/active.pem` inside `activate()`, and `fsync`s `/data`.
4. When `publish_certificate()` fails, it unlinks any staged temporary file without altering `/data/active.pem`. `hub_renew()` removes `/data/renewal.failed` on success and creates `/data/renewal.failed` (`0600`, `O_EXCL | O_NOFOLLOW`) on failure when `/data` is writable. During `serve()`, a renewal failure logs to stderr and shows an alert on `GET /` while the existing certificate continues serving.
5. On every 1-second timer tick (`Hub.next() == 2`), `serve()` calls `Hub.reload()`. `hub_reload()` checks `stat("/data/active.pem")` against the cached `st_ino` and `st_ctim` and calls `load_trust()` whenever the file changes, swapping `identity.context` for new TLS connections while established connections finish on their existing `SSL` objects. If `/data/active.pem` is missing or fails validation (including an issuer or host mismatch), `hub_reload()` returns `false` and `serve()` logs `"Refusing an invalid Hub certificate or changed identity."` and exits `1`.
6. Replacing the private issuer requires initializing a new `/data` volume, reinstalling the new `/data/issuer.crt` on browsers, and re-pairing agents against the new fingerprint.

## Container runtime and allocator

The default `runtime` target in `deploy/hub/Dockerfile` runs `/usr/local/bin/cendele hub serve` as UID/GID `10500:10500` with owner-only `/data` (`0700`) and static assets in `/app/assets`, exposing TCP port `8443`. It sets `ENV MALLOC_MMAP_THRESHOLD_=1048576` so Ubuntu's glibc allocator satisfies the transient `32 MiB` scrypt password-derivation allocation via `mmap` and returns it to the kernel on free instead of retaining it in the main heap arena; see [Isolate Hub scrypt password memory from heap reuse](../../adr/0200-hub-scrypt-mmap-threshold.md).

`deploy/hub/compose.yaml` publishes port `8443` only on `${CENDELE_BIND}`, mounts the `state` volume at `/data`, enables `read_only: true`, mounts an `8 MiB` `tmpfs` at `/tmp` (`noexec,nosuid,nodev`), drops all capabilities (`cap_drop: [ALL]`), sets `no-new-privileges:true`, restarts with `unless-stopped`, and limits local container logs to two `2 MiB` files.

## Limits

- Configured `HOST` length: `1`–`253` bytes; DNS label length: `1`–`63` bytes (`src/access/native/hub.h`, `src/access/native/state.c`).
- Administrator password length: `12`–`256` bytes; scrypt parameters: `N = 32768`, `r = 8`, `p = 3`, `64 MiB` maxmem (`~32 MiB` transient allocation) (`src/access/native/state.c`).
- Private issuer validity: `3650` days, EC `prime256v1`, `CA:TRUE,pathlen:0` (`src/access/native/trust.c`).
- Serving certificate validity: `90` days; automatic renewal threshold: `<= 30` days (`30 * 86400` s); scheduled renewal check: every `86400` s; hot-reload poll: every `1` s (`src/access/trust.blood`, `src/access/native/trust.c`, `src/access/native/https.c`).
- Minimum TLS protocol version: `TLS 1.2` (`TLS1_2_VERSION`) (`src/access/native/trust.c`).
- Hub runtime container limits: `MALLOC_MMAP_THRESHOLD_=1048576` (`1 MiB`), `/tmp` `tmpfs` `8 MiB`, container logs `2 MiB` x `2` files (`deploy/hub/Dockerfile`, `deploy/hub/compose.yaml`).
- SQLite busy-wait budget on `/data/hub.db`: `1500` ms burst capacity (`HUB_DB_BUSY_TIMEOUT_MS`) enforced process-wide via `sqlite3_busy_handler()` inside `hub_open_database()` (`src/access/native/hub.h`, `src/access/native/state.c`) across Access, Registration, and Membership; non-exhausted budgets reset via `hub_database_idle()` (`src/access/native/https.c`) after `100` ms of event-loop idle (`HUB_DB_BUSY_IDLE_MS`), and any budget (including after exhaustion) restores automatically once `1500` ms elapse with no `SQLITE_BUSY` events even under steady traffic, keeping cumulative queued waits bounded below the browser's `3000` ms snapshot timeout and the native agent's `4000` ms pairing timeout.
- Test-only hooks compiled under `CENDELE_TESTING`: `hub_now()` reads Unix seconds from `/tmp/cendele-time` or `CENDELE_TEST_TIME`, and `publish_certificate()` fails when `CENDELE_TEST_FAIL_RENEW` is set or `/tmp/cendele-fail-renew` exists.

## Decisions

- [Keep a local issuer and one administrator](../../adr/0001-local-hub-trust.md)
- [Isolate Hub scrypt password memory from heap reuse](../../adr/0200-hub-scrypt-mmap-threshold.md)
