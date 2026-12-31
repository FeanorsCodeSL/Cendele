# Observation reporting and admission
[Registration](README.md) · [System specification](../README.md)

Read this for the native agent's session handshake, monotonic one-second sampling schedule, `/proc/meminfo` and `/proc/self/status` parsing, Hub observation validation and admission rules, HTTP status responses, and retry backoff.

## Open an agent session

1. `cendele agent run` in `src/registration/main.blood` calls `saved_registration()`, which opens `/var/lib/cendele` (`agent_open_state(false)`), loads `/var/lib/cendele/agent.json` (`agent_load`), and validates `hub`, `fingerprint`, `id`, and `token`; invalid or missing state exits `1`.
2. `Agent.connect(saved.fingerprint, saved.token)` initializes the pinned OpenSSL-backed libcurl handle (see [Pairing, credentials, and agent installation](pairing.md)) with `Authorization: Bearer <token>`. Failure exits `1`.
3. `run_agent` in `src/registration/sampler.blood` calls `start_collectors()` once and enters the one-second sampling loop with an empty `Upload.generation` and `Upload.sequence = 0`.
4. Whenever `state.generation` is empty (initial start, Hub restart, or session conflict), `deliver` posts `{}` to `POST <hub>/api/v1/session` with timeout `budget_ms(next)` (clamped to `1000` ms in `sampler.blood`).
5. On the Hub, `authenticated_request` in `src/registration/ingest.blood` requires an absent `Origin` header, matching `Host`, and `Authorization: Bearer <64-lowercase-hex>` (maximum 71 bytes read; missing, malformed, or unmatched tokens return `401`; database errors return `503`).
6. `open_agent_session` verifies the body decodes as `SessionRequest` (`400` otherwise), generates a 64-lowercase-hex `generation`, and calls `hub_agent_session` in `src/registration/native/hub_registration.c` to upsert `TEMP TABLE live(id, generation, sequence=0, tick=-1)` (preserving any existing `latest` and `latest_slot` until overwritten or evicted). Success returns `201` `{"generation":"<64-hex>"}`; storage or RNG failures return `503`.
7. If the agent receives a non-`201` status it returns that status to backoff handling; if the decoded `generation` is not 64 hex characters, `deliver` returns `0` (triggering backoff).

## Sample on a monotonic one-second schedule

1. `run_agent` captures a monotonic `start = std.sys.Clock.now()` in nanoseconds. Each loop iteration computes `tick = (now - start) / 1_000_000_000 + 1` (starting at `1`; overdue ticks are skipped automatically) and `next = start + tick * 1_000_000_000`.
2. `collect(tick, now + 500_000_000)` records Unix wall seconds (`std.time.wall_ns() / 1_000_000_000`), invokes `begin_collection(tick, deadline_ns)` with a `500` ms deadline, reads `/proc/meminfo` once via `read_memory` and `/proc/self/status` once via `read_agent_memory`, constructs a version-1 `Observation`, and invokes `collect_extra(mut sample, deadline_ns)`.
3. `read_memory` parses `MemTotal:` and `MemAvailable:` lines expecting `<label> <u64> kB` with `kb <= 18014398509481983` (preventing `kb * 1024` overflow). When `MemTotal > 0`, it emits `memory_total` in bytes and emits `memory_available` only when `MemAvailable <= MemTotal`; missing, malformed, non-`kB`, or zero `MemTotal` yields an empty `Measurement`. `read_agent_memory` takes the `VmRSS:` line in the same format and emits `agent_memory` in bytes only within `1..=9007199254740991`; a missing, malformed, zero or larger value leaves it absent.
4. When `tick >= state.retry_at`, `deliver` assigns `sample.generation`, computes `sample.sequence = state.sequence + 1` (starting at `1` and continuing monotonically across session rotations within the same process), JSON-encodes the observation, rejects payloads above `65536` bytes locally with `413` without sending, checks `budget_ms(next) > 0` (returning `0` if expired), commits `state.sequence = sample.sequence`, and sends `POST <hub>/api/v1/reports` with timeout `budget_ms(next)`.
5. Before every `curl_easy_perform`, `agent_post` in `src/registration/native/agent_https.c` sets `CURLOPT_FRESH_CONNECT` whenever `time(NULL) >= expires` (the earlier of the peer leaf and issuer `notAfter` times), forcing a fresh TLS handshake and re-verification against the pinned issuer across certificate expiry or renewal.
6. After delivery (or a skipped backoff tick), `run_agent` sleeps for `next - finished` when `finished < next`. Missed or overdue ticks are never queued.

## Validate and admit observations on the Hub

1. `evhttp_set_max_body_size` in `src/access/native/https.c` rejects bodies above `65536` bytes (64 KiB) with HTTP `413` before `submit_report` runs.
2. After `Bearer` authentication (`401` on invalid or revoked token, `503` on lookup error), `submit_report` in `src/registration/ingest.blood` decodes `ReportHeader` (`400` on missing version or invalid JSON) and requires `header.version == 1` (`422` otherwise).
3. `submit_report` decodes the full `Observation` (`400` on malformed JSON or mismatched field types) and checks `valid_envelope`: `is_hex(sample.generation, 64)`, `sample.sequence > 0`, and `valid_observation(sample)` in `src/registration/contracts.blood`.
4. `valid_observation` validates:
   - `tick`, `sequence`, `timestamp`, optional `memory_total`, optional `memory_available`, and optional `services[].missing_seconds` each `<= 9007199254740991` (`2^53 - 1`).
   - Optional `agent_memory` in `1..=9007199254740991`. Zero is refused because a running process always has resident memory.
   - Finite numeric ranges: `memory_stall_pct` and `gpu_pct` in `[0.0, 100.0]`; `gpu_watts` in `[0.0, 100000.0]`; `gpu_celsius` and `system_celsius` in `[-273.15, 1000.0]`; `network[].rx_bps` and `tx_bps` in `[0.0, 1.0e15]`.
   - When `memory_total` is present: `memory_total > 0` and, if `memory_available` is also present, `memory_available <= memory_total`; `memory_available` may also appear without `memory_total`.
   - `services` and `stopped` hold at most eight entries combined. Each stopped address follows the endpoint rules below, is unique and must be absent from `services`. Omitting `stopped` indicates no explicit stop evidence.
   - Collection caps and label character sets: `network` `<= 32` (`port` `1..64` in `[A-Za-z0-9-_.:]`, `transport` `"ethernet"` or `"rdma"`, optional `link` `1..32` in `[A-Za-z0-9-_ ]`); `services` `<= 8` (`endpoint` `1..96` in `[A-Za-z0-9.:-\[\]]`, `generation` `1..96` in `[A-Za-z0-9-_.:]`, `names` `<= 16` each `1..160` in `[A-Za-z0-9._-/:]` not starting with `/` or `.` and with at most one `/`, `engines` `<= 16` with `scope` `1..64` in `[A-Za-z0-9-_.:]` and `buckets` `<= 128`); `peers` `<= 32` (ports `1..65535`, IPs `1..45` in `[A-Za-z0-9.:]`); `addresses` `<= 32` (`1..45` in `[A-Za-z0-9.:]`).
   - When present: `driver.version` `1..32` in `[A-Za-z0-9.]`, `services[].coordination` in `1..=65535`, and `driver.source`, `driver.support`, `services[].kind`, `services[].limited` and `peers[].kind` one of the values listed in [Shared wire structs](contracts.md#shared-wire-structs).
   - Deferred to per-field inference withholding: `valid_service` intentionally does not reject out-of-range `engine.cache`, `bucket.upper_seconds`, or integer bounds on `tokens`, `completed`, `running`, `waiting`, `first_count`, or `bucket.count` at admission so invalid engine metrics are withheld per-field in [Read service performance](../inference/performance.md#derive-service-readings) without discarding the rest of the Spark's observation.
5. On a valid report, `submit_report` re-encodes `sample` with `std.json.encode(sample)` so unknown optional fields are dropped before storage and downstream hooks (see [Re-encode admitted observations and poll snapshots over HTTP](../../adr/0300-observation-reencode-and-browser-polling.md)).
6. `hub_accept_observation` in `src/registration/native/hub_registration.c` executes `UPDATE live SET sequence=?1, tick=?2, latest=?3, latest_slot=NULL WHERE id=?4 AND generation=?5 AND sequence<?1 AND tick<?2`:
   - Updated (`1`): calls `report_admitted(id, json)` (handing the sanitized JSON to the [history window](../history/window.md), which assigns `latest_slot` via `hub_assign_latest_slot` and later clears `latest` via `hub_expire_latest` on eviction without resetting `generation`, `sequence`, or `tick`) and replies `204` with an empty body.
   - No row updated and `(id, generation)` absent from `live` (`0`): replies `409` `application/json` with `{"error":"session"}`.
   - No row updated and `(id, generation)` present in `live` (`2`, meaning `sequence` or `tick` is less than or equal to the last admitted value): replies `409` `application/json` with `{"error":"sequence"}`.
   - Database error (`-1`): replies `503`.
7. Rejected reports never modify `live` and never invoke `report_admitted`.

## Handle responses and backoff

1. `204`: `record_result` resets `state.delay = 1` and `state.retry_at = 0`, logging `"Reporting to the Hub."` on status transition.
2. `401`: `run_agent` writes `"Agent credential rejected. Pair again."` to stderr and exits `1`. Because `deploy/agent/cendele-agent.service` sets `RestartPreventExitStatus=1 2`, systemd does not restart an agent whose credential was revoked.
3. `409`: `record_result` resets `state.delay = 1` and `state.retry_at = 0` and decodes `Conflict`. When `error == "session"`, it clears `state.generation` so the next tick opens a fresh session while keeping `state.sequence` monotonic; when `error == "sequence"` (duplicate sequence or stale tick), it discards the report without rotating `state.generation`.
4. `status <= 0` (including TLS verification failure `-1`, network/timeout error `0`, and malformed session reply `0`), `429`, or `>= 500`: `record_result` sets `state.retry_at = tick + state.delay` and doubles `state.delay` up to `4` (1 s, 2 s, 4 s backoff), skipping intermediate uploads without queuing old readings.
5. Other `4xx` responses (`400`, `413`, `422`): `record_result` resets `state.delay = 1` and `state.retry_at = 0`, logs the HTTP status on change, and discards the rejected observation without retrying it.

## Limits

- Sampling cadence: 1 second monotonic; `tick` starts at `1` and skips overdue ticks.
- Collection deadline: `500` ms from tick start (`now + 500_000_000` ns).
- Upload timeout: remaining tick budget `budget_ms(next)`, clamped to `1000` ms in `sampler.blood`; `0` ms skips upload and enters backoff.
- Request body cap: 64 KiB (`65536` bytes) enforced on both agent and Hub (`413`).
- `Authorization` header cap on Hub: 71 bytes (`"Bearer "` plus 64 lowercase hex characters).
- Backoff sequence: 1, 2, and 4 ticks (seconds), capped at 4 ticks; at most one upload in flight and no backlog queue.
- Replay protection: strictly increasing `sequence > 0` and `tick` within a volatile `generation`; `tick`, `sequence`, `timestamp`, `memory_total`, `memory_available`, `agent_memory`, and `services[].missing_seconds` capped at `9007199254740991` (`2^53 - 1`).
- Volatile session state: `live` resides in SQLite `TEMP` memory and starts empty after Hub restart or credential replacement.

## Decisions

- [Bind each Spark to a permanent identity and a short-lived pairing code](../../adr/0002-agent-identity.md)
- [Re-encode admitted observations and poll snapshots over HTTP](../../adr/0300-observation-reencode-and-browser-polling.md)
