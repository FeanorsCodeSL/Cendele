# Engineering
[System specification](../README.md)

How to change this repository: the rules to read for each kind of change, when the change is done, the conventions the code follows, and the [architectural decisions](#architectural-decisions) that govern the toolchain and build. Terms are in the [glossary](../../../GLOSSARY.md).

## What it owns

The repository's conventions, workspace and Docker ignore configuration (`workspace.blood`, `.dockerignore`), single-role build, release packaging, and verification scripts (`scripts/*.py`), GitHub Actions CI and tag-release workflows (`.github/workflows/ci.yml`, `.github/workflows/release.yml`), test support harnesses and Blood unit test layout (`tests/support/**`, `tests/blood/**`), the release installation product contract ([INST-01](stories/install.md)), and the documentation checker (`scripts/docs/check_knowledge_base.py`) with its configuration (`docs/knowledge-base.json`).

## Your change

| Your change | Rules to read | Done when |
|---|---|---|
| Any change | [Documentation governance](../../DOCUMENTATION_GOVERNANCE.md) | The documents the [review triggers](../../DOCUMENTATION_GOVERNANCE.md#review-triggers) name are updated and the [Gate 1 commands](../../agents/verify.md#gate-1-deterministic-checks-reference) exit `0` |
| Engineering work | [Conventions](#conventions) and [References](../references.md) | Build staging and affected [Gate 1 commands](../../agents/verify.md#gate-1-deterministic-checks-reference) exit `0` |
| Measurement or benchmark change | [Trial protocol](../../../tests/hardware/protocol.md) and [comparison](../measurement/comparison.md) | Recompute known pairs, denominators, target boundaries and missing-data outcomes through the release CLI. Identify hardware evidence separately. |

## Conventions

Use `Cendelë` in text for people and `cendele` for command names.

[The build script](../../../scripts/build.py) stages one role at a time (`hub` → `access`, `agent` → `registration`, `measure` → `measurement`) in a temporary pinned Blood workspace copied from `workspace.blood` and `src/<base>`. A feature manifest at `src/<area>/feature.json` declares role keys, each with optional `requires` (area names), `files` (paths relative to that area), `link` (FFI arrays: `symbols`, `libs`, `c_sources`, `c_flags`, `include_dirs`), `extern` (a local `.ffi` file of additional operations spliced into `pub extern service Hub` or `Agent` in `main.blood`) and `hooks` (Blood statements keyed by `registry.blood` function name). The `shared` list is read only from the staged role's own base package manifest (`src/<base>/feature.json`, currently `src/registration/feature.json`) to retain files listed under another role key and rewrite `namespace <ROLES[other]>` to `namespace <base>`, rather than from arbitrary feature manifests discovered by `features(role)`. Staging resolves dependencies in stable area-name order and rejects unresolved prerequisites, invalid paths, duplicate feature files, unknown link fields and undefined hooks. Assets from `src/*/assets/*` share a flat namespace only when `role == "hub"`; duplicate asset names fail staging. When `"linux: Link {"` is present in `package.blood` (excluding pure-Blood `measure`), staging injects `-Wall -Wextra -Werror` and appends `-DCENDELE_TESTING` when `--testing` is passed (`TESTING=1` in Docker builds).

Keep Blood compiler tests in `tests/blood/<area>/<role>/*_tests.blood`; staging copies tests for active areas into the staged package so they compile in the staged role's namespace. Use `python scripts/check.py <ID|all>` and `python scripts/live.py <ID|all>` to run deterministic and live suites. Shared Hub test fixtures live in `tests/support/hub.py` (including `hold_database_lock()` for synchronized SQLite lock-contention checks against `/data/hub.db`). [The harness](../../../scripts/harness.py) reads fourth-level story headings (`#### <ID> — `) from product contracts and checks for `STORY:<ID>` citations in `tests/cases/<ID>.py` and `tests/live/<ID>.py`; Blood compiler tests that cite a story use `test "<ID> ..."` headings under `tests/blood/`. The [playbook](../../agents/verify.md) lists prerequisites, commands and `.artifacts/<ID>/` evidence outputs.

Release and test images build through the role-specific SDK targets (`hub-sdk`, `agent-sdk`, `measure-sdk`) in [deploy/hub/Dockerfile](../../../deploy/hub/Dockerfile). The `agent-sdk` stage supplies the static [HTTP archive](../discovery/models.md) (`/transport/libcendele_http.a`, `curl-COPYING`, `curl-version`) and checksum-pinned [NVIDIA headers](../hardware/gpu.md) (`/driver/driver_version.h`, SDK include trees and `/driver/COPYING`). When those paths exist, staging copies `/driver` inside the Blood package, enables `-DCENDELE_GB10`, links `libcendele_http.a` and exports `curl-COPYING`, `curl-version` and `nvidia-COPYING` beside the agent binary. A direct invocation of `scripts/build.py` in the base `toolchain` stage without `/transport` or `/driver` links system `libcurl` and compiles the NVML adapter for development. Measure exported builds.

[The release packager](../../../scripts/package.py) assembles deterministic release bundles (`cendele-agent_<deb-ver>_arm64.deb`, `cendele-agent_<ver>_linux_arm64.tar.gz`, `cendele-measure_<ver>_linux_{amd64,arm64}.tar.gz`, version-pinned `compose.yaml`, `install-hub.sh`, `install-hub.ps1`, `install-agent.sh`, and `SHA256SUMS`) with normalized archive timestamps, root ownership, LF maintainer scripts, and `--select-aliases` semver alias gating. `.github/workflows/ci.yml` runs static documentation, Compose, POSIX shell, Windows PowerShell (`windows-scripts`), and full Gate 1 checks on pull requests and pushes targeting `dev` or `main`. `.github/workflows/release.yml` validates semver `v*` tags, publishes immutable multi-architecture `ghcr.io/feanorscodesl/cendele-hub` images, verifies ARM64 `.deb` and `cendele-measure` archives, and creates the GitHub Release. Only public repositories attach `actions/attest-build-provenance` attestations to the image digest and release files. After verification and publication, `--select-aliases` promotes `vX.Y` for the newest stable patch in that series and `latest` for the newest stable release overall. Prereleases promote neither alias.

The release workflow runs [check_release.py](../../../scripts/check_release.py) with `HUB_DIGEST` set to the published index digest. It excludes attestation manifests and requires both `linux/amd64` and `linux/arm64` child digests before running either image. Each platform must return exit `2` and `Usage: cendele hub` from its own image. [Installer coverage](../../agents/verify.md#installer-coverage) distinguishes these published-image checks from the offline workflow tests.

## Architectural decisions

- [Use pinned Blood 0.0.24 with C FFI adapters and server-rendered HTML](../../adr/1100-blood-ffi-ssr-stack.md)
- [Stage each Cendelë role into an isolated temporary Blood workspace](../../adr/1101-single-role-feature-staging.md)
- [Publish multi-architecture GHCR Hub images and deterministic ARM64 Spark packages](../../adr/1102-release-packaging-and-distribution.md)
