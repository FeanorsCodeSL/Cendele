# Findings fragment — Engineering (T11)

Verified build, packaging and harness defects discovered while auditing `engineering` (`scripts/build.py`, `deploy/hub/Dockerfile`, `scripts/harness.py`). Consolidate into `plans/documentation-findings/investigation.md` for `/triage`; no product code or tests were modified.

## Code defects

1. **`scripts/build.py:173-177` — Unchecked `/driver/COPYING` copy during agent export.**
   - **Effect:** `build()` guards copying `/transport/curl-COPYING`, `/transport/curl-version` and `/driver/COPYING` solely behind `if role == "agent" and Path("/transport").exists():` (line 173), without verifying that `/driver/COPYING` exists. Any agent build environment supplying `/transport` without `/driver` fails at line 176 with `FileNotFoundError` instead of skipping `nvidia-COPYING`.
   - **Evidence:** `stage()` checks `/driver` independently via `if role == "agent" and Path("/driver/driver_version.h").is_file():` at `scripts/build.py:143-145`, whereas `build()` at `scripts/build.py:173-176` executes `shutil.copyfile("/driver/COPYING", output / "nvidia-COPYING")` unconditionally whenever `/transport` exists.

2. **`deploy/hub/Dockerfile:5,70,79` — Unused `libjson-c-dev` and `libjson-c5` packages installed in build and runtime images.**
   - **Effect:** The `toolchain` stage installs `libjson-c-dev` (line 5), and both `agent-check` (line 70) and the production Hub `runtime` stage (line 79) install `libjson-c5` even though no source file or linker declaration uses `json-c`, needlessly expanding image size and OS patch surface.
   - **Evidence:** Searching `src/`, `deploy/` and `scripts/` for `json-c`, `json_c` and `json.h` matches only `deploy/hub/Dockerfile:5,70,79`. `src/access/package.blood` links `["event_openssl", "event", "ssl", "crypto", "sqlite3"]`, `src/registration/package.blood` links `["curl", "ssl", "crypto"]` and no `src/*/feature.json` adds `json-c`.

3. **`scripts/harness.py:64-67` — Unconditional Hub Docker image build for standalone `COST-01` runs.**
   - **Effect:** Running `python scripts/check.py COST-01` or `python scripts/live.py COST-01` builds the full Hub Docker image (`cendele/hub:<scope>-<channel>-<arch>`) even though `COST-01` runs only the offline `measure` CLI image (`CENDELE_MEASURE`), adding unnecessary build time and Hub toolchain/native-library compilation to measurement-only runs.
   - **Evidence:** `scripts/harness.py:64-66` always calls `build_image(scope, arch, not live)` for `platforms = [native]` before checking whether any selected story uses the Hub, whereas lines 67-70 gate `CENDELE_AGENT` (`not story.startswith(("HUB-", "COST-"))`) and `CENDELE_MEASURE` (`"COST-01" in stories`). Neither `tests/cases/COST-01.py`, `tests/live/COST-01.py` nor `tests/support/measurement.py` references `CENDELE_HUB_*`.

## Test coverage gaps

`Engineering` has no user-facing product contract (`stories/*.md`). As an engineering gap, `scripts/build.py` staging and export error branches (such as `/transport` present without `/driver`, `shared` manifest scoping and duplicate asset detection) have no direct Python unit tests outside full Docker role builds.
