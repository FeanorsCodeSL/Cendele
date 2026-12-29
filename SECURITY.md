# Security policy

## Supported versions

Security fixes are published for the latest release in the current minor series (`0.1.x`). Because the native DGX Spark agent statically links a minimal HTTP-only build of `libcurl`, upgrade to the latest release to receive `libcurl` and dependency security updates.

## Reporting a vulnerability

Please do not open public GitHub issues for suspected security vulnerabilities.

Report vulnerabilities privately using [GitHub Private Vulnerability Reporting](https://github.com/FeanorsCodeSL/Cendele/security/advisories/new). Include:

- A description of the affected component (Hub container, native Spark agent, installer scripts, or release packaging)
- Steps to reproduce or a proof of concept
- Any relevant version tag, host architecture, or configuration details

We will acknowledge reports and coordinate a fix before public disclosure.

## Security model

Cendelë is designed for private networks:

- The Hub binds to an explicit private host address by default on Linux hosts, runs as a read-only container with all Linux capabilities dropped, and authenticates browsers and Sparks using a local private X.509 issuer stored in the Hub `/data` volume.
- The Spark agent opens no listening ports, runs under an unprivileged `cendele` systemd service with strict filesystem and syscall restrictions, and verifies the Hub's TLS chain and pinned SHA-256 issuer fingerprint before transmitting pairing codes or observations.
- Release artifacts are published with `SHA256SUMS` manifests and, on public releases, GitHub build provenance attestations (`gh attestation verify`).
