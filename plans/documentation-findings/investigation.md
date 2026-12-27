# Investigation: Documentation audit code defects and test-coverage gaps

## Destination

Hand off every verified product code defect, build/packaging issue, and test-coverage gap uncovered during the Cendelë linked knowledge base audit and conversion (`FeanorsCodeSL/company#83`) for `/triage`. No product code or automated/live tests were modified during documentation conversion.

## Decisions-so-far

- **Documentation reflects current code authority:** All documentation pages under `docs/specification/`, `docs/adr/`, `docs/agents/verify.md`, `tests/hardware/protocol.md`, and `GLOSSARY.md` describe the verified present-tense behavior of the current codebase and match what existing automated and live tests prove.
- **Defects and test gaps tracked separately:** Every defect and test gap below is preserved here with exact `path:line`, effect, and evidence for `/triage` classification into Bug Lane, Design Lane, Free Lane, or `wontfix`.

## Open decisions

- **Ready next:** Run `/triage` against the 15 code/build defects and the test-coverage gaps below to decide which become Bug Lane fixes, Design Lane improvements, or `wontfix` decisions.

## Exploration & Evidence

### Verified code and build defects

#### Access

1. **`src/access/native/state.c:175` — Missing `sqlite3_busy_timeout()` on `/data/hub.db`**
   - **Effect:** `/data/hub.db` is opened with SQLite's default `0 ms` busy timeout. Concurrent database access between `cendele hub serve` (`hub_record`, `hub_create_session`, `hub_revoke_session`, plus separate handles in `src/registration/native/hub_registration.c:23` and `src/membership/native/membership.c:29`) and an on-demand `cendele hub renew` process can immediately fail with `SQLITE_BUSY`, causing `hub renew` to exit `1` or HTTP handlers to return `503`.
   - **Evidence:** `src/access/native/state.c:175` calls `sqlite3_open_v2(HUB_DB, ...)` with no `sqlite3_busy_timeout()` call anywhere under `src/access/native/`.

#### Registration

2. **`src/registration/contracts.blood:122-125` — Missing `Engine` and `Bucket` range validation in `valid_service`**
   - **Effect:** Observations with out-of-range or non-finite `engine.cache`, non-finite or `<= 0` `bucket.upper_seconds`, or integers above `2^53 - 1` (`9007199254740991`) in `tokens`, `waiting`, `first_count`, `bucket.count`, or `missing_seconds` are admitted with HTTP `204` instead of rejected with HTTP `400`.
   - **Evidence:** `valid_service` checks only `safe_label(engine.scope, "-_.:", 64)` and `engine.buckets.len() <= 128`.

3. **`src/registration/contracts.blood:135-138` — Unchecked `memory_available` when `memory_total` is absent and no `2^53 - 1` cap**
   - **Effect:** Reports containing `memory_available` without `memory_total`, or arbitrary `u64` values above `2^53 - 1` in `memory_total`/`memory_available` (losing precision in JavaScript), are admitted with HTTP `204` instead of HTTP `400`.
   - **Evidence:** `valid_observation` checks `memory_available <= total` only inside `if sample.measurements.memory_total is .Some(total)` and applies no `<= 9007199254740991` cap on memory fields.

4. **`src/registration/main.blood:24-30,63` vs `src/registration/pairing.blood:17-23,53` — Uppercase hex pairing code mismatch**
   - **Effect:** Entering an uppercase hex pairing code passes agent CLI validation, submits to `POST /api/v1/pair`, receives HTTP `401`, and burns one of the 5-in-60s pairing attempts.
   - **Evidence:** `main.blood:24-30` (`hex_string`) permits `A-F`, while `pairing.blood:17-23` (`is_hex`) permits only lowercase `a-f`.

5. **`src/registration/roster.blood:103` vs `src/registration/main.blood:39-42` — Displayed pairing command omits `:PORT` on port 443**
   - **Effect:** When the Hub is accessed on default HTTPS port `443` with a bare `Host` header, running the rendered Add Spark pairing command fails with agent CLI exit `2`.
   - **Evidence:** `roster.blood:103` interpolates `https://$host` verbatim, whereas `hub_url` (`main.blood:39-42`) rejects any URL without an explicit `:PORT`.

6. **`src/registration/roster.blood:115-122` vs `src/registration/assets/snapshot.js:29` — Tiny nonzero memory rendered as `"0 GiB"` in SSR**
   - **Effect:** On initial page render before the first snapshot poll, nonzero `memory_available` below `0.005 GiB` renders as `"0 GiB"`, then changes to `"<0.01 GiB"` once `snapshot.js` runs.
   - **Evidence:** `memory_reading` (`roster.blood:115-122`) returns `"$whole GiB"` when `fraction == 0`, while `seriesValue` (`snapshot.js:29`) formats `0 < scaled < 0.005` as `"<0.01 GiB"`.

#### History

7. **`src/history/native/history.c:61,94,100` — `pending` primary key overwrites held future slots**
   - **Effect:** Because `pending` uses `id TEXT PRIMARY KEY` rather than `PRIMARY KEY(id, slot)`, a re-anchored report arriving before a jitter-held `slot == now + 1` point promotes overwrites and silently drops the future point, leaving a false gap.
   - **Evidence:** `history.c:61` defines `CREATE TABLE pending(id TEXT PRIMARY KEY, ...)` and `history.c:94,100` prepare and execute `INSERT OR REPLACE INTO pending` (`history.c:92` binds the contact anchor).

#### Discovery

8. **`src/discovery/metrics.blood:106-109,161-166` — Conflicting `vllm:time_to_first_token_seconds_count` series survive**
   - **Effect:** Conflicting `first_count` series for the same engine scope set `bad_buckets` (clearing buckets) and overwrite `first_count` instead of setting `conflict = true` (dropping the engine), letting an inconsistent `first_count` survive into inference.
   - **Evidence:** `metrics.blood:106-109` sets `series.bad_buckets = true` while lines `88,99,103` set `series.conflict = true`.

9. **`src/discovery/native/peers.c:104-113,130-135` — Dual-stack IPv6 wildcard listeners do not deduplicate `AF_INET` bindings**
   - **Effect:** A Linux dual-stack `[::]:port` wildcard listener (`IPV6_V6ONLY = 0`) does not mark configured `AF_INET` bindings on that port as `duplicate = true`, allowing duplicate scrapes of the same vLLM server.
   - **Evidence:** `shared_listener` (`peers.c:108`) requires `b->family == family`.

#### Membership

10. **`src/membership/decisions.blood:97-110,119-131` — Indefinite stale trap on offline or removed worker**
    - **Effect:** When a persisted `confirmed` or `dismissed` choice references a worker that is offline, unreported after restart, or evicted after 900 seconds, `retain_choice` keeps the choice indefinitely and `apply_choices` downgrades the Serving Spark to `status: "unresolved"`, `basis: "stale"`, `eligible: false`, `reviewable: false` with no UI or API recovery until the model or service generation changes.
    - **Evidence:** `retain_choice` lines `105-108` return `true` when a saved worker is absent or stale, and `apply_choices` lines `124-129` overwrite the candidate to unreviewable `stale`.

11. **`src/membership/decisions.blood:155-169` — Premature choice deletion from pending future observation**
    - **Effect:** A jitter-held future observation stored in `state.pending` is immediately promoted in a cloned `visible` state, used to prune `state.choices`, and persisted to `/data/hub.db`, stripping a live saved choice up to one second before the observation's slot arrives.
    - **Evidence:** `admit_membership` lines `156-169` advance `visible` to `slot`, prune `state.choices`, and call `save_membership`.

12. **`src/membership/native/membership.c:29` — Shared `/data/hub.db` opened without `sqlite3_busy_timeout()`**
    - **Effect:** Concurrent writers on `/data/hub.db` (such as `cendele hub renew` or session/registration writes) can fail immediately with `SQLITE_BUSY`, causing fail-closed startup failure in `hub_membership_open` or `503 Cannot save match.` in `hub_membership_save`.
    - **Evidence:** `membership.c:28-59` opens `HUB_DB` with `sqlite3_open_v2` and no `sqlite3_busy_timeout()`.

#### Overview

13. **`src/overview/assets/timeline.js:28-30,201-205,333-335` (and lines `269,278-282`; `src/overview/page.blood:14`) — Misaligned memory-history marker, offline port summary, and first-load disconnect**
    - **Effect:** (a) Whenever `now - oldest < 899` (when the Hub's monotonic clock is below 899 seconds, such as early host uptime or a test clock below 899), `.memory-history svg .marker` uses `xPosition(selected)` across `[oldest, now]` while `history.js:62-68` plots on fixed 900 s (`899 + slot - now`), misaligning the marker (and `V160` exceeds `viewBox="0 0 900 96"`); (b) `.port-summary` shows `"Gap"` when offline (`status === "offline"`) while `hardware.js` shows `"Offline"`, and shows `"Unavailable"` instead of `"Awaiting data"` when `awaiting`; (c) if the first snapshot fetch fails before any success, `snapshot.js:46-48` does not fire `cendele:disconnected`, leaving `#view-time` stuck at `"Connecting…"`.
    - **Evidence:** `timeline.js:28-30,201-205,269,278-282,333-335,343-348` and `page.blood:14`.

#### Measurement

14. **`src/measurement/report.blood:67-71,105-115` and `src/measurement/main.blood:45-51` — Order tracking and partial output cleanup**
    - **Effect:** (a) Missing the `order == 1` half of a pair adds a spurious `"invalid_order"` alongside `"missing_baseline"`/`"missing_monitored"`; (b) dropping one half of a middle pair stops `previous_order` updates and triggers false `"non_alternating_order"` on the next alternating pair; (c) if `write_all` fails after `.CreateNew` creates `REPORT`, the partial file stays on disk blocking retries (and a `close` error masks the write error).
    - **Evidence:** `report.blood:67-71,105-115` and `main.blood:45-53`.

#### Engineering (build and harness)

15. **`scripts/build.py:173-177`, `deploy/hub/Dockerfile:5,70,79`, and `scripts/harness.py:64-67` — Export guard, unused library, and unnecessary Hub build**
    - **Effect:** (a) `build.py:173-176` copies `/driver/COPYING` whenever `/transport` exists without checking `/driver/COPYING`, crashing with `FileNotFoundError` if `/driver` is absent; (b) `Dockerfile:5,70,79` installs unused `libjson-c-dev` and `libjson-c5` in `toolchain`, `agent-check`, and `runtime`; (c) `harness.py:64-67` builds the full Hub Docker image even for standalone `COST-01` runs.
    - **Evidence:** `scripts/build.py:143-145,173-177`, `deploy/hub/Dockerfile:5,70,79`, `scripts/harness.py:64-70`.

### Test-coverage gaps

1. **Access (`tests/cases/HUB-01.py`, `HUB-02.py`):** No automated assertions for `Retry-After: 60` on `429`, login failure-streak reset on success, 32-session verifier eviction, universal security headers on `/login`/`/assets/base.css`/errors, `GET /assets/{file}` extension/traversal filtering, expired-certificate HTTP `503`, or `hub_reload()` exit `1`.
2. **Registration (`tests/cases/PAIR-01.py`, `tests/live/PAIR-01.py`):** No automated test proving `"No listener on the Spark"` (e.g. verifying `/proc/net/tcp*` or `listen` denial); no automated or live test proving physical Hub/Spark co-location (tracked in `plans/spark-monitoring/proof.md`).
3. **Hardware (`tests/support/hardware.py:105-118`, `tests/cases/HOST-01.py:25-49`):** `Sensors.gpu_sample` writes one shared timestamp to all three GB10 offsets, leaving independent per-counter expiry, timestamp reversal, unchanged-value recovery, and seqlock retries in `src/hardware/native/gb10.c:98-136` untested.
4. **History (`tests/cases/LIVE-01.py`, `LIVE-02.py`, `tests/live/LIVE-02.py`):** No test steps `hub_now()` mid-run to verify wall-clock jump immunity; no Chromium slow-tab pagination recovery test or 16 MiB queued-snapshot `503 Retry-After: 1` test; no Chromium assertion on rendered `"· Memory stale · <N> s ago"` age text; no post-reconnect gap-vs-zero browser check.
5. **Discovery (`tests/cases/FIND-01.py`, `tests/live/FIND-01.py`, `tests/support/discovery.py`):** No separate-machine HTTP probe isolation test (loopback only); no automated tests for `bindings.len() > 7` discard, unseen-binding 1/2/4 backoff, 40 KiB bucket shedding, or wildcard `shared_listener` deduplication; physical vLLM check pending.
6. **Inference (`src/inference/series.blood`, `assets/inference.js`, `tests/cases/RATE-01.py`, `tests/live/RATE-01.py`):** No distinct unavailability reason emitted or asserted for withheld latency; untested browser panel states (`Stale · N s`, `Unavailable` P95 with `>= 20` tokens, `Count unavailable`, multi-engine summary, `Service unavailable`, agent gap/no-readings notices, Spark detail filtering, historical selection, and `[data-inference-totals]`).
7. **Membership (`tests/cases/GROUP-01.py`, `tests/live/GROUP-01.py`, `matcher_tests.blood`):** No assertions on rendered `basis` uncertainty explanations; no live Chromium dismissal click test; no restart-survival test for `dismissed` choices; no Chromium `409` conflict UI test; no tests for corrupt `/data/hub.db` `user_version`/choices fail-closed startup, `> 256` choices `503`, or overlapping-confirm `409`.
8. **Overview (`tests/cases/VIEW-01.py`, `tests/live/VIEW-01.py`):** `#earlier`/`#later` step buttons, `#back-live` focus restoration, collapsed `.port-summary` busiest-port selection and `>= 1 GiB/s` formatting, `<details class="hardware">` expansion, `#source-name`, `#engine-source`, `#reporting` warnings, and explicit long-name line wrapping or text-clipping checks (`tests/cases/VIEW-01.py` asserts text presence and `scrollWidth <= innerWidth` only) are not asserted.
9. **Measurement (`tests/cases/COST-01.py`, `tests/live/COST-01.py`, `report_tests.blood`):** Multiple per-trial assessment reasons (`invalid_elapsed_s`, `missing_samples`, `invalid_missed`, `invalid_empty_hub`, `unexpected_inference`, `duplicate_empty_hub`, `steady_mib > peak_mib`, duplicate `(kind, name)`, forbidden `browser` on `*-0`, non-`host` on disabled, `empty_hub` with optional `host` entries), repetition/empty-Hub mismatches (`missing_monitored`, `changed_hardware`, `changed_prompt_mix`, `changed_warmup`, `changed_elapsed_s`, `empty_hub` hardware mismatch, failing `empty_hub` alongside a valid one), CLI exit `1` vs `2`/bounds/`0600` mode, deterministic `idle-*` tests, missing assertion in `tests/live/COST-01.py:45-48` that `group["generation_delta_tps"] is None` on idle scenarios, and physical hardware trials remain untested.
10. **Engineering (`scripts/build.py`):** No direct Python unit tests for `scripts/build.py` staging and export error branches outside full Docker builds.

## Out of scope

- Fixing any defect or adding any test in this investigation; all items await `/triage`.
