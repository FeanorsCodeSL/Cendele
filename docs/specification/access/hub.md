# Hub trust and sessions
[Access](README.md) · [System specification](../README.md)

Read this for the trust and request boundaries of the [private Hub](../../adr/0001-local-hub-trust.md). The [operator guide](../../../README.md) owns the installation commands.

The default target in the [Dockerfile](../../../deploy/hub/Dockerfile) runs only the Hub. Only the native agent build needs the [Spark driver headers](../hardware/readings.md#read-the-gpu). The [comparison command](../measurement/README.md) is a separate build. It requires no Hub access, credentials or mounted Hub state.

The Ubuntu Hub runtime sets `MALLOC_MMAP_THRESHOLD_=1048576`. With the image's allocator this keeps the large temporary allocation for password checking separate from normal heap reuse. Measure resident memory after repeated sign-ins as well as the peak during one. Password derivation still needs about 32 MiB of temporary space. The [comparison](../measurement/comparison.md) includes the peak.

## Identity

1. `hub init` requires a private writable `/data` owned by the service user. It stores a salted OpenSSL scrypt verifier and host identity in `hub.db`. The private issuer uses `issuer.key` and `issuer.crt`. Only the latter is distributed.
2. `hub serve` validates the administrator and issuer, verifies the named serving certificate in `active.pem` and exposes the leaf followed by its issuer. A damaged initialized volume requires operator recovery.
3. At startup and daily, `renewal_due` checks for 30 days or less remaining on a 90-day certificate. `hub_renew` stages and validates the certificate and key before an atomic rename. `hub_reload` activates a verified replacement on a running process. If staging fails, the dashboard warns while the serving certificate remains valid. A writable volume retains the failure marker in `/data/renewal.failed` until a successful retry. Private issuer replacement requires renewed client trust.

## Browser requests

1. The dispatcher checks the configured authority and rejects foreign origins. Sign-in requires a challenge from the sign-in form. Five failed attempts within 60 seconds per peer and operation suppress further attempts with HTTP 429.
2. A successful sign-in sets a secure, HTTP-only, same-site session cookie. SQLite holds at most 32 session verifiers for up to 12 hours. The volume survives process restarts. Protected responses disallow caching.
3. Browser writes require a matching origin and request-forgery token. Signing out revokes the active session. An anonymous request for the overview redirects to sign-in. Unauthenticated data requests return HTTP 401.
