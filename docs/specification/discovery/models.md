# Local models and metrics
[Discovery](README.md) · [System specification](../README.md)

Read this for how the Spark agent builds its local vLLM binding allowlist, scrapes `/metrics` and `/v1/models`, parses Prometheus series, filters display names, rotates service generations, caps `Observation.services` at 40 KiB, and renders the Hub `Served models` panel. Shared wire types (`ServiceEvidence`, `Engine`, `Bucket`) and Blood extension hooks are owned by [Shared wire, hook, and browser contracts](../registration/contracts.md); socket and `/proc` worker inspection live in [Coordination peer and worker checks](peers.md).

## Local binding allowlist and transport

Startup configuration runs in `configure_discovery()` (`src/discovery/local.blood`) via the `start_collectors` hook (`src/discovery/feature.json`), backed by `agent_discovery_config()` and `agent_bind_service()` (`src/discovery/native/discovery.c`, `struct binding` in `src/discovery/native/discovery.h`).

1. The agent registers `127.0.0.1:8000` unconditionally as the first binding.
2. `agent_discovery_config()` opens `/etc/cendele/agent.json` with `O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK`, checks `S_ISREG(status.st_mode)`, `status.st_size > 0`, and `status.st_size <= 4096`, and reads the full file. Missing, symlink, non-regular, empty, oversized, or partially read files return `0` bytes and leave only `127.0.0.1:8000` and default `coordination_port` `29501`.
3. `configure_discovery()` decodes `DiscoveryConfig { bindings: Vec<LocalBinding>, coordination_port: u64 = 29501 }` and passes `coordination_port` to `agent_coordination()` (`src/discovery/native/peers.c`), which accepts `1..=65535` and keeps `29501` otherwise.
4. If `config.bindings.len() > 7`, `configure_discovery()` returns immediately, discarding every entry in `config.bindings` while keeping `127.0.0.1:8000` and the accepted `coordination_port`.
5. Otherwise, each `LocalBinding { ip, port }` passes to `agent_bind_service()`, which stores up to `MAX_SERVICES` (`8`) bindings. It rejects port `0` or `> 65535`, empty or NUL-containing strings, non-literal hostnames, unspecified (`0.0.0.0`, `::`), multicast, IPv4 limited broadcast (`255.255.255.255`), and IPv6 link-local addresses. IPv4-mapped IPv6 addresses (`::ffff:a.b.c.d`) unwrap to `AF_INET`; accepted addresses normalize via `inet_ntop` to `<ip>:<port>` or `[<ip>]:<port>` and deduplicate by canonical `endpoint` string.

On each tick, `inspect_links()` ([Coordination peer and worker checks](peers.md)) sets `binding.local = true` only when `binding.ip` matches an active `IFF_UP` local interface address and `binding.port != coordination`, and marks redundant non-specific wildcard-listener bindings `binding.duplicate = true` (same-family for `0.0.0.0` and `IPV6_V6ONLY = 1` `[::]` listeners, and cross-family across IPv4 and IPv6 for dual-stack `IPV6_V6ONLY = 0` `[::]` listeners, while preserving address-specific listeners on the same port). Only bindings with `local && !duplicate` are queried over HTTP.

Local HTTP requests in `enqueue()` (`src/discovery/native/discovery.c`) target `http://<endpoint>/metrics` and `http://<endpoint>/v1/models` with `CURLOPT_PROTOCOLS_STR = "http"`, `CURLOPT_PROXY = ""`, `CURLOPT_FOLLOWLOCATION = 0L`, `CURLOPT_NOSIGNAL = 1L`, `CURLOPT_INTERFACE = b->ip`, `CURLOPT_CONNECTTIMEOUT_MS = 80L`, `CURLOPT_TIMEOUT_MS = 180L`, and no `Authorization` or `Cookie` headers. Both release and test Docker agent images link the HTTP-only static `libcendele_http.a` archive while keeping OpenSSL dynamically linked, governed by [Link the agent with an HTTP-only libcurl build](../../adr/0010-agent-http-dependencies.md).

## Collection flow, backoff, and payload cap

Per-tick collection runs through `begin_discovery()` and `collect_discovery()` (`src/discovery/local.blood`), invoked by `begin_collection` and `collect_extra` (`src/discovery/feature.json`) inside the agent's 500 ms collection window (`src/registration/sampler.blood`).

1. `begin_discovery(tick, deadline_ns)` calls `agent_discover()`, which starts a background `read_metrics` thread with `deadline = min(budget, 240 ms)` unless an earlier collector thread is still running (`pthread_tryjoin_np`).
2. `read_metrics` executes `inspect_links()` ([Coordination peer and worker checks](peers.md)) and then `acquire(false, deadline)` using `CURLM` to fetch `GET /metrics` concurrently for every binding where `local && !duplicate && tick >= source.due`. Before scraping, `acquire()` runs two state-reconciliation passes: first, on non-duplicate `local` bindings with `wildcard_known`, a `SPECIFIC -> WILDCARD` transition clears the binding's old specific cache so the incoming wildcard takes over without mixing counters across unrelated listeners, and a `WILDCARD -> SPECIFIC` transition hands off any observed wildcard cache to `handoff_to` before clearing the binding so a newly added `SO_REUSEPORT` specific listener preserves any existing wildcard outage on the fallback binding; second, for `duplicate` aliases (skipping departed `!local` bindings confirmed as `SPECIFIC`), `acquire()` wakes and hands off any observed `WILDCARD` cache to `duplicate_of` when `!rep->observed` (or resets `rep->due = 0` once when an observed non-wildcard alias transitions to duplicate, leaving unseen-service backoff intact on stable unobserved duplicates) and clears the superseded alias (`saved = 0`, `due = 0`, `observed = false`, `listener_kind = UNKNOWN`). `append_body()` enforces the `262,144`-byte (`256 KiB`) limit and rejects any response containing a NUL byte; only `CURLE_OK` with HTTP `200` sets `source.accepted = true`, and rejected buffers are zeroed immediately. `agent_save_service()` updates `source.observed` from `!read.state.generation.is_empty()` (so malformed HTTP `200` bodies without a valid service run never block later handoff) and updates three-state `source.listener_kind` (`UNKNOWN`, `SPECIFIC`, `WILDCARD`) from `binding.wildcard` only when `available && binding.wildcard_known` (clearing to `UNKNOWN` when `!observed` and preserving prior `listener_kind` across transient netlink dump failures).
3. `collect_discovery()` waits via `agent_discovery_ready()` until `min(now + remaining_budget, deadline)`. If the thread does not finish by then, `collect_discovery()` returns without adding service or peer entries so hardware readings continue unaffected.
4. `read_services()` reads each binding's cached `ServiceState` (`8,192`-byte native buffer) and accepted `/metrics` body (zeroing `source.body` on transfer in `agent_local_read()`), parses metrics via `parse_metrics()`, and checks `due_inventory(state, metrics, tick)`. When any binding requires inventory, `agent_refresh_models()` runs `acquire(true, now + min(budget, 180 ms))` to fetch `GET /v1/models` concurrently with a `65,536`-byte (`64 KiB`) NUL-free response cap.
5. `evidence()` updates `ServiceState`, persists it via `agent_save_service()`, and builds `Option<ServiceEvidence>`:
   - When `metrics.engines` is non-empty (`available = true`), `update_inventory()` updates names and generation, sets `last_seen = tick` and `backoff = 1`, and schedules `due = tick + 1` (1 Hz polling).
   - When `metrics.engines` is empty (`available = false`), `state.names` clears immediately. If `last_seen == 0` (never observed), `due` becomes `tick + backoff` and `backoff` doubles along `1 -> 2 -> 4` ticks (`agent_save_service()` updates `source.due` only when `source.due <= tick`, preserving pending backoff across skipped ticks), and `evidence()` returns `.None`. If `last_seen > 0` (known service), `due` remains `tick + 1` (1 Hz polling) and `evidence()` emits `ServiceEvidence` with `available = false`, empty `names` and `engines`, and `missing_seconds = Some(tick - last_seen)`.
6. `collect_discovery()` budgets `40,960` bytes (`40 KiB`) for the sum of encoded `ServiceEvidence` JSON payloads in binding order. When an encoded service exceeds the remaining budget, `collect_discovery()` clears `engine.buckets` across all engines of that service and re-encodes; if the service still exceeds remaining bytes, `collect_discovery()` skips that service and continues to subsequent bindings ([Subordinate model aliases with safe-name redaction and shed histogram buckets first](../../adr/0600-model-name-redaction-and-bucket-shedding.md)).

## Metrics parsing

`parse_metrics()` (`src/discovery/metrics.blood`) reads `/metrics` line by line and skips lines exceeding `2,048` bytes.

- `process_start_time_seconds <value>`: parses a finite float in `(0.0, 99999999999.0]` into `ServiceMetrics.start`.
- Only two-field lines starting with `vllm:` whose metric name matches one of `vllm:generation_tokens_total`, `vllm:num_requests_waiting`, `vllm:kv_cache_usage_perc`, `vllm:time_to_first_token_seconds_count`, or `vllm:time_to_first_token_seconds_bucket` are processed.
- `labels()` rejects duplicate label keys, unquoted values, values containing `"` or `\`, and any key outside `model_name`, `engine`, and `le`. `model_name` is retained only when `display_name()` accepts it (an unsafe `model_name` leaves `labels.model` empty without discarding the metric line); `engine` must parse as `u64` (omitted `engine` defaults to `"service"`); a non-empty `le` label is rejected on any metric other than `vllm:time_to_first_token_seconds_bucket` (`le=""` is accepted).
- Encountering a 17th distinct engine scope (`index >= 16`) or two conflicting valid `model_name` labels aborts the entire parse and returns empty `ServiceMetrics`.
- `vllm:kv_cache_usage_perc` accepts finite floats in `[0.0, 1.0]`; differing duplicate values mark `series.conflict = true`. The four integer-valued metrics require exact integers in `[0, 9007199254740991]` (`2^53 - 1`, `unsigned_count()`). Differing duplicate `vllm:generation_tokens_total` or `vllm:num_requests_waiting` values mark `series.conflict = true` and drop the engine. Differing duplicate `vllm:time_to_first_token_seconds_count` values set `series.bad_buckets = true` and overwrite `series.value.first_count`, clearing buckets while allowing the engine and overwritten `first_count` to survive.
- `accept_bucket()` accepts `le="+Inf"` (`upper_seconds: .None`) and finite positive `le` bounds up to `128` buckets per engine; duplicate bounds must carry equal counts. `complete_buckets()` sorts finite bounds ascending with `+Inf` last and requires `first_count`, at least 2 buckets, non-decreasing cumulative counts `<= first_count`, and a `+Inf` count equal to `first_count`. Any invalid or incomplete histogram clears `engine.buckets` while preserving throughput, queue, and cache readings on that engine.
- Finalization omits conflicted engines and engines whose four scalar fields (`tokens`, `waiting`, `cache`, `first_count`) are all `.None`.

## Model naming and generation rotation

Inventory filtering and run tracking live in `src/discovery/inventory.blood`.

- `due_inventory()` triggers a `/v1/models` fetch when `metrics.engines` is non-empty and at least one condition holds: `state.refresh_at <= tick` (`15`-tick cadence after each refresh), `metrics.model != state.model`, or `changed_run()` is true.
- `model_names(metrics.model, body)` puts safe `metrics.model` first and decodes `ModelInventory { data: Vec<ModelCard { id: str }> }`. When `metrics.model` is non-empty, `/v1/models` aliases are accepted only if `inventory.data` contains an entry matching `metrics.model`; otherwise all inventory entries are ignored and `[metrics.model]` is returned. Up to `16` unique names passing `display_name()` are retained.
- `display_name()` requires `safe_label(text, "._-/:", 160)` and rejects `..`, `:/`, more than one `/`, empty segments, segments starting with `.`, `-`, `:`, or `_`, case-insensitive prefixes `sk-`, `hf_`, `ghp_`, `github_pat_`, `eyj`, `bearer`, substrings `secret`, `password`, `token`, `api_key`, `api-key`, `apikey`, suffixes `.pem` and `.key`, and runs of `32` or more consecutive ASCII alphanumeric characters.
- `changed_run()` and `update_inventory()` rotate `ServiceState.generation` on first discovery (`generation.is_empty()`), any missed tick (`last_seen + 1 != tick`), any change in `process_start_time_seconds` (`state.start != metrics.start`), a canonical model change when both compared names are non-empty (`!metrics.model.is_empty() && !state.canonical.is_empty() && metrics.model != state.canonical`, or on refresh when `!canonical.is_empty() && !state.canonical.is_empty() && canonical != state.canonical`; filling an empty stored canonical name does not rotate the generation), or a per-scope counter decrease (`tokens` or `first_count`). Adding aliases while `names[0]` stays unchanged preserves the generation.
- A rotated generation is `"start-<start>"` when `metrics.start` is non-empty and differs from `state.start`, or a 32-character lowercase hex `agent_run_id()` (`16` bytes from `RAND_bytes` in `src/discovery/native/discovery.c`) otherwise. An idle restart with unchanged start indicator, counters, and model across contiguous ticks is unobservable and keeps the active generation.

## Hub Served models panel

`discovery_panel()` (`src/discovery/panel.blood`, hooked on `overview_panels` and `detail_panels` in `src/discovery/feature.json`) and `src/discovery/assets/discovery.js` + `src/discovery/assets/discovery.css` render `<section data-discovery="$spark"><h2>Served models</h2>...`.

- Server-side rendering skips agents where `contact_lapsed(agent.id)` is true or `agent.latest` is absent.
- Browser updates listen to `cendele:snapshot`, `cendele:history`, and `cendele:selection`; in live mode (`state.history?.selected == null`) the panel reads `agent.latest` and skips agents with no reading or `agent.age_ms >= 1000`, and in historical mode it reads `state.history.point(agent.id, slot)?.observation`.
- The panel stays `hidden` when no qualifying agent has a reading. When at least one qualifying agent has a reading and zero services exist, the empty `<ul>` reveals `No local vLLM service detected.`.
- Each service card displays `<agent.name> · <service.endpoint>` with `data-service="available"` or `"missing"` and a status label:
  - `available == true` with names: `service.names` joined by `" · "`.
  - `available == true` with empty `names`: `Model name unavailable`.
  - `available == false` with `(missing_seconds ?? 3) < 3`: `Waiting for metrics`.
  - `available == false` with `(missing_seconds ?? 3) >= 3`: `Service unavailable`.

## Limits

- `/etc/cendele/agent.json`: regular file (`O_NOFOLLOW`), max `4,096` bytes; `> 7` entries in `bindings` discard all configured bindings; `coordination_port` valid range `1..=65535` (default `29501`).
- Local bindings: `MAX_SERVICES = 8` (`127.0.0.1:8000` plus up to `7` configured bindings); bindings matching `coordination_port` are excluded from HTTP scraping.
- HTTP timeouts and budgets: `80 ms` connect timeout, `180 ms` request timeout, `240 ms` background discovery deadline (inside the agent's `500 ms` collection budget), `180 ms` `/v1/models` refresh budget.
- HTTP response caps: `262,144` bytes (`256 KiB`) for `/metrics`, `65,536` bytes (`64 KiB`) for `/v1/models`, NUL bytes rejected, HTTP `200` only, no redirects, no proxies, no credentials.
- Parser bounds: `2,048` bytes per `/metrics` line, `16` engine scopes per endpoint, `128` buckets per engine, counts `<= 9,007,199,254,740,991` (`2^53 - 1`), `process_start_time_seconds` in `(0, 99999999999]`.
- Inventory and payload bounds: `16` display names per service (`<= 160` bytes each), `15`-tick inventory refresh interval, `1 -> 2 -> 4`-tick backoff for unseen bindings, `1 Hz` polling for seen bindings, `8,192`-byte per-binding `ServiceState` cache, `40,960`-byte (`40 KiB`) `Observation.services` JSON cap shedding buckets before skipping services.
- Panel thresholds: `< 3 s` missing renders `Waiting for metrics`; `>= 3 s` renders `Service unavailable`; live panel hides readings when `contact_lapsed` (SSR) or `agent.age_ms >= 1000` (browser).

## Decisions

- [Discover serving endpoints from bounded local evidence](../../adr/0005-bounded-local-discovery.md)
- [Link the agent with an HTTP-only libcurl build](../../adr/0010-agent-http-dependencies.md)
- [Subordinate model aliases with safe-name redaction and shed histogram buckets first](../../adr/0600-model-name-redaction-and-bucket-shedding.md)
