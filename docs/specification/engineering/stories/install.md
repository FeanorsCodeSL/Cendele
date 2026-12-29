# Install and maintain Cendelë from releases
[Engineering](../README.md) · [User stories](../../stories.md)

Product contract for verified release installation, in-place upgrades, clean uninstallation, release packaging, and continuous delivery workflows.

## User Stories

### Install, upgrade, and remove Cendelë

#### INST-01 — Install and maintain Cendelë from releases

**Story.** As the administrator, I want verified release installers for the Dockerized Hub and the DGX Spark agent, so that I can install, upgrade, and remove Cendelë without compiling from source or losing trust and paired Sparks.

- **AC1:** Given a Linux, DGX Spark, TrueNAS, macOS, or Windows host with Docker Compose, when I run the Hub installer, then it verifies the release Compose file checksum against `SHA256SUMS`, binds an explicit private IPv4 or IPv6 address by default on Linux hosts while requiring explicit opt-in for wildcard or public bindings (and defaults to `0.0.0.0` on macOS and Windows Docker Desktop with an explicit bind override), initializes an empty Hub volume once for the chosen host name, exports `cendele.crt` with its exact DER SHA-256 fingerprint matching the Hub's output, starts the hardened read-only Hub container, and refuses accidental re-initialization of an existing volume.
- **AC2:** Given an installed Hub with existing identity and paired Sparks, when I upgrade the Hub, then it ignores inherited image environment overrides, recreates the container on the requested image version, verifies the running container uses the target image ID, and preserves its `/data` volume, issuer certificate, and paired Sparks; when I uninstall the Hub, then by default it stops the container while keeping `/data`, and with purge it requires verified installation ownership before removing only managed files and its own volume without touching foreign directories, foreign volumes, or symlinks.
- **AC3:** Given an Ubuntu 24.04 ARM64 DGX Spark, when I install the `cendele-agent` `.deb` package, then it declares its OpenSSL 3 and systemd dependencies, installs `/usr/bin/cendele`, the hardened `/lib/systemd/system/cendele-agent.service`, and `copyright`, `curl-COPYING`, `curl-version`, and `nvidia-COPYING` under `/usr/share/doc/cendele-agent/`, creates or validates the dedicated unprivileged `cendele` account and private state directories, migrates only a verified stock manual `/etc/systemd/system/cendele-agent.service` while preserving custom administrator overrides and preserving systemd enabled and active states independently, keeps credentials and configuration across upgrades, keeps state on remove, and deletes state (and only a Cendelë-created `cendele` account) on purge.
- **AC4:** Given a DGX Spark or an unsupported host, when I run `install-agent.sh`, then it rejects non-ARM64 hosts cleanly, fetches `SHA256SUMS` and the release artifact from one resolved release, refuses installation before changing the host if the checksum fails, supports `.deb` and tarball installation, supports in-place upgrade and uninstall (keep or purge), and leaves an unpaired agent stopped until paired.
- **AC5:** Given built release binaries for a semantic version, when `scripts/package.py` assembles a release twice from identical inputs, then both runs produce byte-identical artifacts including the ARM64 agent `.deb` and tarball, Linux `amd64` and `arm64` `cendele-measure` archives, version-pinned `compose.yaml`, installer scripts, and `SHA256SUMS`.
- **AC6:** Given the repository's GitHub Actions workflows, when pull requests or pushes target default branches then Linux Gate 1 checks and Windows PowerShell script checks run with least-privilege permissions, and when a `v*` semantic version tag is pushed then the release workflow validates the build, builds and verifies the multi-architecture Hub image and release artifacts before promoting mutable aliases, attests both the image digest and release files when the repository is public, publishes the GitHub Release (marking prereleases automatically), and promotes `vX.Y` and `latest` only when the stable tag is the newest in its series.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| INST-01 | AC1 | `tests/cases/INST-01.py::HubInstallLifecycle.test_release_compose_and_posix_installer`, `tests/cases/INST-01.py::HubInstallLifecycle.test_windows_installer_lifecycle`, `tests/live/INST-01.py::main` |
| INST-01 | AC2 | `tests/cases/INST-01.py::HubInstallLifecycle.test_release_compose_and_posix_installer`, `tests/cases/INST-01.py::HubInstallLifecycle.test_windows_installer_lifecycle`, `tests/live/INST-01.py::main` |
| INST-01 | AC3 | `tests/cases/INST-01.py::ReleasePackagingAndDebLifecycle.test_arm64_deb_lifecycle_migration_and_ownership`, `tests/live/INST-01.py::main` |
| INST-01 | AC4 | `tests/cases/INST-01.py::ReleasePackagingAndDebLifecycle.test_verified_agent_installer_script_and_fallback`, `tests/live/INST-01.py::main` |
| INST-01 | AC5 | `tests/cases/INST-01.py::ReleasePackagingAndDebLifecycle.test_deterministic_release_bundle_and_measure_archives`, `tests/live/INST-01.py::main` |
| INST-01 | AC6 | `tests/cases/INST-01.py::WorkflowContracts.test_ci_and_release_workflow_contracts` |
