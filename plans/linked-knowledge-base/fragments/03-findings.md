# Registration code findings and test-coverage gaps

Verified during `T03` against `src/registration/**`, `deploy/agent/**`, `tests/cases/PAIR-01.py`, `tests/live/PAIR-01.py`, and `tests/blood/registration/**`. No product code or tests were modified.

## Code defects

1. **`src/registration/contracts.blood:122-125` (`valid_service`) — Missing field validation on `Engine` and `Bucket` values.**
   - **Effect:** Observations with out-of-range or non-finite `engine.cache`, non-finite or `<= 0` `bucket.upper_seconds`, or integers exceeding `2^53 - 1` (`9007199254740991`) in `tokens`, `waiting`, `first_count`, `bucket.count`, or `missing_seconds` are admitted with HTTP `204` instead of rejected with HTTP `400`.
   - **Evidence:** `valid_service` checks only `!safe_label(engine.scope, "-_.:", 64) || engine.buckets.len() > 128` at lines 122–125 and never inspects `engine.cache`, `engine.tokens`, `engine.waiting`, `engine.first_count`, `service.missing_seconds`, or individual `Bucket` fields.

2. **`src/registration/contracts.blood:135-138` (`valid_observation`) — Unchecked `memory_available` when `memory_total` is absent and missing `2^53 - 1` cap on memory fields.**
   - **Effect:** Reports containing `memory_available` without `memory_total`, or arbitrary `u64` values above `2^53 - 1` in `memory_total`/`memory_available` (which lose precision in JavaScript), are admitted with HTTP `204` instead of rejected with HTTP `400`.
   - **Evidence:** Lines 135–138 validate `memory_available <= total` only inside `if sample.measurements.memory_total is .Some(total)` and apply no `<= 9007199254740991` check to `memory_total` or `memory_available` (unlike `tick`, `sequence`, and `timestamp` at line 128).

3. **`src/registration/main.blood:24-30,63` vs `src/registration/pairing.blood:17-23,53` — Uppercase hex pairing code mismatch between agent CLI and Hub.**
   - **Effect:** An operator entering an uppercase hex pairing code passes agent CLI validation, sends the code over HTTPS, receives HTTP `401`, and burns one of the client IP's 5-in-60s pairing attempts.
   - **Evidence:** `main.blood:24-30` (`hex_string`) permits `A-F` (`c >= 65 && c <= 70`) and validates the prompted code at line 63, whereas `pairing.blood:17-23` (`is_hex`) permits only `a-f` (`97..102`) and rejects uppercase input as `accepted = 0` at line 53.

4. **`src/registration/roster.blood:103` vs `src/registration/main.blood:39-42` — Displayed pairing command omits `:PORT` on default port 443.**
   - **Effect:** When the Hub is accessed on default HTTPS port `443` with a `Host` header lacking `:443`, copying and executing the Add Spark command fails immediately with CLI exit code `2`.
   - **Evidence:** `roster.blood:103` interpolates `https://$host` verbatim, whereas `main.blood:39-42` (`hub_url`) splits `authority` on `:` via `rsplit_once(":")` and rejects any URL without an explicit port `1..65535`.

5. **`src/registration/roster.blood:115-122` vs `src/registration/assets/snapshot.js:29` — SSR rounds tiny nonzero memory values to `"0 GiB"` while client renders `"<0.01 GiB"`.**
   - **Effect:** On initial page render before the first snapshot poll, a nonzero `memory_available` below `0.005 GiB` (`< 5,368,709` bytes) renders as `"0 GiB"` (indistinguishable from a measured zero), then switches to `"<0.01 GiB"` once `snapshot.js` and `roster.js` run.
   - **Evidence:** `roster.blood:115-122` (`memory_reading`) returns `"$whole GiB"` (`"0 GiB"`) whenever `fraction == 0`, while `snapshot.js:29` (`seriesValue`) checks `if (scaled > 0 && scaled < 0.005) return "<" + display.format(0.01) + " " + unit`.

## Test-coverage gaps

1. **No automated test proves `"No listener on the Spark"`** (dropped from `docs/specification/registration/README.md` `Outcomes to preserve`).
   - **Evidence:** `deploy/agent/cendele-agent.service:32` specifies `SystemCallFilter=~listen accept accept4` and `src/registration/` binds no listening socket, but neither `tests/cases/PAIR-01.py`, `tests/live/PAIR-01.py`, nor `tests/blood/registration/**` verifies absent listening sockets (e.g. via `/proc/net/tcp*`) or exercises `listen`/`accept` denial.

2. **No automated or live test proves physical Hub/Spark co-location** (dropped from `docs/specification/registration/stories/pairing.md`).
   - **Evidence:** `tests/cases/PAIR-01.py` and `tests/live/PAIR-01.py` label one containerized agent `"Local Hub"` sharing the disposable Docker Hub container's network namespace on a single Linux VM; they do not test the native systemd agent running on an actual Spark host alongside the Docker Hub container (tracked as pending physical validation in `plans/spark-monitoring/proof.md`).
