# T1 — Open a trusted private dashboard

Status: Integrated

Branch: t1-access

Worktree: .worktrees/t1-access

Session: spark-monitoring

Deliver an administrator from local setup to an authenticated empty dashboard, renewal and sign-out. Initialize the trust volume before serving, protect the key and support renewal without changing issuer. Set the Hub name from the installation command. Reject unknown origins and unauthenticated data requests. Supply the two-architecture image definition, reproducible test build, local console and browser harness.

- Mapped User Stories — HUB-01, HUB-02
- Blocked by: none
- Own `workspace.blood`, `src/access/package.blood`, `src/access/main.blood`, `src/access/trust.blood`, `src/access/session.blood`, `src/access/dashboard.blood`, `src/access/assets/base.css`, `deploy/hub/Dockerfile`, `deploy/hub/compose.yaml`, `scripts/check.py`, `scripts/live.py`, `scripts/build.py`, `scripts/harness.py`, `src/access/native/**`, `src/access/assets/**`, `tests/support/**`, `tests/cases/HUB-01.py` and `tests/live/HUB-01.py`, `tests/cases/HUB-02.py` and `tests/live/HUB-02.py`.
- Contract — Define `cendele hub init`, `cendele hub renew`, `cendele hub serve`, `/login`, `POST /logout` and `/`. Ship the first usable HTTPS image, a persisted single-admin verifier, a protected empty view, and a feature registry for independently built route and view providers. The IPv4/IPv6 address or DNS name must match the certificate. No second administrator or default login. Use a native OpenSSL/libevent adapter. Provide restricted state storage, asset registration, protected route extensions and deterministic build composition per executable. Hub, agent and measurement each ship as cendele in their own environments. Pin Blood v0.0.24 and validate both Linux archives. Require Docker with arm64 emulation on x86 hosts. Lock any added package dependencies.

## Verification

- HUB-01 Gate 1 — `python scripts/check.py HUB-01`. On both image architectures, initialize once, sign in, reopen after restart, then sign out. Reject repeat setup, missing or corrupt state, wrong credentials, excessive attempts, foreign origins and forged changes. Protect the dashboard and sign-out, set secure cookies and prevent private caching.
- HUB-01 Gate 2 — `python scripts/live.py HUB-01`. Start the container, establish browser trust and sign in. Capture the empty dashboard, restart it, then sign out and verify a protected page asks for sign-in. Repeat on each authorized host and record the architecture.
- HUB-02 Gate 1 — `python scripts/check.py HUB-02`. Check automatic and manual renewal with a verified client. Failed renewal warns and keeps a still-valid certificate. At expiry without renewal, with a different issuer, or with the wrong name, the verified connection fails before a password can be sent.
- HUB-02 Gate 2 — `python scripts/live.py HUB-02`. In the disposable installation, record the issuer and serving certificate fingerprints, renew, reopen the trusted page and compare them. Replace the test issuer and capture the browser warning without bypassing it.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](../delivery.md#verification-contract) and attach the observations to the ticket.

## Documents to update

- `docs/specification/access/README.md` and `docs/specification/access/hub.md` for the behavior and public surface above.
- `docs/specification/access/stories/hub.md` for HUB-01, HUB-02 and `docs/specification/stories.md` for its index row.
- `docs/adr/0001-local-hub-trust.md` and `docs/adr/README.md` for the access decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for access and `src/access/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for HUB-01, HUB-02.
- `README.md` (installation, browser trust and sign-in), `docs/knowledge-base.json` (enable story citation checks for delivered tests), `docs/specification/engineering/README.md` (build and verification rules), `docs/specification/references.md` (pinned toolchain and trust references), `docs/DOCUMENTATION_GOVERNANCE.md` (add a trigger mapping packaging and private trust changes to setup instructions and verification). `GLOSSARY.md` (issuer and session).

## Integration evidence

Revision 5024a9f integrated at dbe3462. Gate 1 ran `python scripts/check.py all` with two native Blood tests on both target architectures, three HUB-01 cases on amd64 and emulated arm64, six HUB-02 cases on amd64 and zero findings from `python scripts/docs/check_knowledge_base.py`. Integration repeated HUB-01 and both local Chromium journeys via `python scripts/live.py all`. Evidence resides under `.artifacts/HUB-01/` and `.artifacts/HUB-02/`. In local Compose the non-root process served a verified login page with no effective Linux capabilities. The empty process read 10,080 KiB RSS after the first page load. This is a spot reading. Independent verification and physical host proof remain outstanding.

[Integration proof and pending physical checks](../proof.md)
