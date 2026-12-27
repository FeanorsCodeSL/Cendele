# Coverage fragment — Engineering (T11)

Mapping of every prior passage from `docs/specification/engineering/README.md` and `docs/agents/verify.md` to its updated location or disposition.

## `docs/specification/engineering/README.md`

| Prior lines | Prior passage | Disposition | Target / reason |
|---|---|---|---|
| 1–4 | `# Engineering`, `[System specification](../README.md)`, scope line linking `GLOSSARY.md` | `moved` (updated in place) | Retained in `docs/specification/engineering/README.md` with link to `#architectural-decisions` |
| 6–8 | `## What it owns` naming only conventions, `check_knowledge_base.py` and `knowledge-base.json` | `moved` (updated in place) | Expanded in `docs/specification/engineering/README.md` to match `docs/specification/implementation.md` (`workspace.blood`, `.dockerignore`, `scripts/*.py`, `tests/support/**`, `tests/blood/**`) |
| 10–16 | `## Your change` table (`Any change`, `Engineering work`, `Measurement or benchmark change`) | `moved` (retained in place) | Preserved in `docs/specification/engineering/README.md` with existing links |
| 20 | Naming rule (`Cendelë` for people, `cendele` for commands) | `moved` (retained in place) | Preserved in `docs/specification/engineering/README.md` (`## Conventions`) |
| 22 | `scripts/build.py` staging summary (`feature.json` keys, `shared`, flat assets, `CENDELE_TESTING`) | `moved` + `linked` | Corrected in `docs/specification/engineering/README.md` (`ROLES` map, comma fix, base-manifest-only `shared`, Hub-only flat assets, `"linux: Link {"` guard for `-Wall -Wextra -Werror` and `-DCENDELE_TESTING`) and linked to `docs/adr/1101-single-role-feature-staging.md` |
| 24 | Blood compiler tests in `tests/blood/<area>/<role>/*_tests.blood`, `check.py`/`live.py`, `harness.py` story headings and `STORY:ID` citations | `moved` (updated in place) | Updated in `docs/specification/engineering/README.md` (`## Conventions`) to document both `STORY:<ID>` in `tests/cases/<ID>.py`/`tests/live/<ID>.py` and Blood `test "<ID> ..."` citations |
| 26 | Role-specific SDKs in `deploy/hub/Dockerfile`, HTTP archive link (`../discovery/models.md`), NVIDIA headers link (`../hardware/gpu.md`), direct base-toolchain development invocation, measure exported builds | `moved` + `linked` | Clarified in `docs/specification/engineering/README.md` (`hub-sdk`/`agent-sdk`/`measure-sdk`, `-DCENDELE_GB10`, exported `curl-COPYING`/`curl-version`/`nvidia-COPYING`), keeping both topic links and linking `docs/adr/1100-blood-ffi-ssr-stack.md` |
| 28–30 | `## Architectural decisions`: `No decision record governs this capability.` | `dropped` | Replaced placeholder with links to `docs/adr/1100-blood-ffi-ssr-stack.md` and `docs/adr/1101-single-role-feature-staging.md` |

## `docs/agents/verify.md`

| Prior lines | Prior passage | Disposition | Target / reason |
|---|---|---|---|
| 1–5 | `# Verification playbook`, scope line, live harness Docker image tag scoping | `moved` (retained in place) | Preserved in `docs/agents/verify.md` |
| 7–9 | `## Prerequisites and environment setup/teardown` (tools, downloads, Chromium image, ephemeral containers/volumes, `.artifacts/<ID>/`) | `moved` (updated in place) | Updated in `docs/agents/verify.md` to add Ubuntu `curl` source (`apt-get source curl`), NVIDIA `open-gpu-kernel-modules` `580.196.07` archive, and Chromium image usage in `check.py` (`HOST-01`, `LIVE-02`, `VIEW-01`) and Python fixtures (`PAIR-01`, `FIND-01`, `GROUP-01`, `RATE-01`) |
| 13–14, 16–24 | Individual story bullets under `## Fast per-ticket / per-bug live checks` (`HUB-01`, `HUB-02`, `PAIR-01`, `HOST-01`, `LIVE-01`, `LIVE-02`, `FIND-01`, `RATE-01`, `GROUP-01`, `VIEW-01`, `COST-01`) | `moved` (retained in place) | Preserved in `docs/agents/verify.md` |
| 15 | `python scripts/live.py all` described as running "every delivered browser journey" | `moved` (corrected in place) | Corrected in `docs/agents/verify.md` to state it runs all 11 contracted live suites: ten Chromium browser journeys plus the offline `COST-01` CLI rehearsal |
| 26–28 | `## Human-gated full sweeps` | `moved` (retained in place) | Preserved in `docs/agents/verify.md` |
| 32–36, 38, 40–44 | Deterministic `scripts/check.py` and `check_knowledge_base.py` bullets under `## Gate 1 deterministic checks reference` | `moved` (retained in place) | Preserved in `docs/agents/verify.md` (`## Gate 1 deterministic checks reference`) |
| 37 (sentence 1) | `python scripts/check.py HOST-01` deterministic sensor and shared GPU checks | `moved` (retained in place) | Preserved in `docs/agents/verify.md` (`## Gate 1 deterministic checks reference`) |
| 37 (sentences 2–3) | Manual physical Spark `/dev/nvidiactl` read-only mapping without NVML/CUDA, independent NVIDIA sample comparison, post-driver-update remeasurement | `moved` | Moved out of `## Gate 1 deterministic checks reference` into `## Manual release and physical-host checks` in `docs/agents/verify.md` |
| 39 | Manual native agent build and `curl-version`, `curl-COPYING` and `ldd .build/linux-arm64/cendele` check | `moved` (updated) | Moved out of `## Gate 1 deterministic checks reference` into `## Manual release and physical-host checks` in `docs/agents/verify.md`, adding exported `nvidia-COPYING` (`scripts/build.py:173-176`) |
