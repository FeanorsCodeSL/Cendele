# Local models and metrics
[Discovery](README.md) · [System specification](../README.md)

Read this for how the Spark agent chooses the addresses it may contact, identifies the engine behind each one, requests only the paths that are safe for that engine, parses the response bodies, filters display names, rotates service generations, caps `Observation.services` at 40 KiB, and renders the Hub `Served models` panel. Shared wire types (`ServiceEvidence`, `Engine`, `Bucket`) and Blood extension hooks are owned by [Shared wire, hook, and browser contracts](../registration/contracts.md); socket and `/proc` inspection live in [Coordination peer and worker checks](peers.md).

## Allowed addresses

`struct service_registry` (`src/discovery/native/discovery.h`) holds up to `MAX_SERVICES` (`8`) services. Everything the agent keeps about a service belongs to its canonical endpoint, so adding or removing one never moves the cache, counters, outage or generation of another.

Configured addresses are registered once at startup by `configure_discovery()` (`src/discovery/local.blood`), through the `start_collectors` hook (`src/discovery/feature.json`):

1. `127.0.0.1:8000`, always.
2. The `bindings` of `/etc/cendele/agent.json`. `agent_discovery_config()` opens the file with `O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK` and requires a regular file of `1` to `4,096` bytes. A missing, symlinked, non-regular, empty, oversized or partially read file, or invalid JSON, leaves only `127.0.0.1:8000` and coordination port `29501`. More than `7` entries discard all of `bindings` and keep `coordination_port`.

Each entry is `{ip, port, kind}`. `kind` is optional and is one of `vllm`, `sglang`, `tensorfold`, `llamacpp`, `ollama`, `trtllm`, `nim-vllm` or `nim-sglang`; any other value counts as absent. `agent_bind_service()` rejects port `0` or above `65535`, text that is not an IP address, and unspecified, multicast, limited-broadcast and IPv6 link-local addresses. IPv4-mapped IPv6 addresses become IPv4.

Automatic addresses come from the engines the [process scan](peers.md#process-scan) finds. After each completed scan `attach_engines()` (`src/discovery/native/listeners.c`):

1. Gives an engine to the service with the same endpoint, or to a configured service that reaches the same wildcard listener.
2. Registers a new endpoint for any other engine. When all eight places are taken it replaces the automatic service whose engine has been gone longest; a configured service or one whose engine is running is never replaced, and without a replaceable one the engine is not shown. A reused place starts empty with a new generation.
3. Gives a container published on several ports to the first configured address among them, and withholds the other configured ones (`service_origin.duplicate`), so one engine never counts twice.
4. Attaches each `llama-server` whose parent is an `ollama` or another `llama-server` to that parent as one of up to `8` runners. A runner is never a service of its own.

## Confirmed departure

After a service has been observed, `check_departure()` starts a per-endpoint timer on fresh [absence evidence](peers.md). Each successive sample tick must confirm absence. Unknown evidence, a skipped tick, a different endpoint, a responding service (even a failed HTTP status), a live engine or a valid reading breaks continuity. A cached refusal, a limited reading held for retry and a surviving publishing proxy cannot establish a return. A complete container scan can bridge its normal four-tick interval, but expiry requires fresh evidence at least 30 elapsed seconds after the first confirmation.

On expiry the agent clears names, counters, generation and coordination. It omits the service from `services` and repeats its endpoint in [`stopped`](../registration/contracts.md#shared-wire-structs) on subsequent discovery reports while tracked. A shared listener cannot end retirement for an unselected alias. An address that returns on a selected binding resumes discovery under the same access rules. Configuration and [selected history](../overview/timeline.md#select-and-compare-a-second) remain intact.

## Identity

An address receives no request other than `GET /v1/models`, or `GET /api/ps` for an Ollama process, until its engine is known and its answer fits. `known_kind()` and `begin_read()` (`src/discovery/requests.blood`) take the expected engine from the first of these that exists:

| Evidence | Holds while |
|---|---|
| `owned_by` in the answer to `GET /v1/models`, through `identify_engine()` | The process and the listening socket stay the same and every answer belongs to that engine |
| The process expected at the listener, from the process scan | The PID keeps its start time and the listening socket keeps its kernel cookie |
| `kind` in `agent.json` | Always |

`accept_confirmation()` then compares the first answer with the expected engine and sets `ServiceState.confirmed`:

| First answer | Result |
|---|---|
| HTTP `200` with a list that names the expected engine or no known one, `401` or `403` | Confirmed |
| HTTP `200` with a list that names another engine | Confirmed as that engine. The options and metrics port of the expected process do not apply to it |
| Any other status below `500`, or a body that is not a list | Not the expected engine. Asked again after `15` ticks or when the socket changes. With `kind` in `agent.json` it counts as confirmed |
| No answer, or `500` and above | An outage. Asked again on the next tick |

- The agent cannot see which process owns a socket, because that needs access to other users' processes. The scan matches user, address and port, so the first question can reach another program of the same user that already holds the port. That program receives one `GET /v1/models` and nothing else.
- An automatic address without its engine gets no request.
- Without a process and without `kind`, `/v1/models` identifies a configured address. HTTP `200` without a known owner, or any other status below `500`, refuses the address: the next question comes after `15` ticks, or at once when its listening socket changes. No answer or a status of `500` and above is an outage and follows the backoff.
- `check_engines()` (`src/discovery/native/discovery.c`) compares PIDs and cookies on every tick before any request. A difference withdraws the process at once and requests a new scan.
- A failed reading, or one without the engine's format, ends the confirmation, the identity that came from an answer and any permission to read SGLang metrics.
- A refused address starts a new generation without `kind`, so it never keeps the engine or model of the program before it.
- `observe_engine()` (`src/discovery/native/listeners.c`) remembers the sockets of an engine across scans until the engine is located again. A separate metrics port is used only while its own socket is the first one seen for that process.
- A changed process or socket clears every remembered fact of the service and rotates its generation.
- The agent cannot see a process that takes over an address less than one tick after the check while the first process stays alive.

## Requests by engine

`src/discovery/requests.blood` plans the requests of one service as pure functions: `begin_read()` gives the first ones and `accept_answer()` turns each answer into the next. `agent_request()` (`src/discovery/native/discovery.c`) accepts only the seven paths of its `resources` table, each only for the kinds listed there, and only the addresses of the service, its metrics port (`/metrics` alone) and its runners (`/slots` alone). It refuses `/slots` when the process is not visible or was started with `--no-slots` or `--sleep-idle-seconds`.

| Kind | Each tick | Names, every 15 ticks or on change | Never requested |
|---|---|---|---|
| `vllm` | `/metrics`; `/v1/metrics` once after HTTP `404` or `501`, which makes the kind `nim-vllm` | `/v1/models` | |
| `sglang` | `/v1/loads` until it names a version from `1.0.1`, then `/metrics` as for `vllm`, with `/v1/loads` every 15 ticks, or before every `/metrics` when the process is not visible | `/v1/models` | `/metrics` before `1.0.1` or with an unknown version, `/health`, `/health_generate`, `/server_info` |
| `tensorfold` | `/metrics` | `/v1/models` | |
| `llamacpp` | `/slots` of the server, or of each runner of a router | `/v1/models` | `/metrics`, `/props` |
| `ollama` | `/slots` of each runner, or `/metrics` without a visible runner or when every runner refuses with `401` or `403` | `/api/ps` | |
| `trtllm` | `/prometheus/metrics` | `/v1/models` | `/metrics`, `/health_generate` |

A known `nim-vllm` or `nim-sglang` starts with `/v1/metrics`. `/metrics` goes to the engine's own metrics port when its start command names a reachable one.

A service that is identified but not fully read is `available` with the readings it gives, its names and a reason in `limited`:

| `limited` | Cause | Asked again |
|---|---|---|
| `metrics-off` | HTTP `404` or `501` from the metrics path; for SGLang also `401`, `403` or a metrics port that another socket took over, and it keeps the readings of `/v1/loads` | After 15 ticks |
| `slots-off` | `--no-slots`, or HTTP `404` or `501` from `/slots` | With the option, never; otherwise after 15 ticks |
| `sleep-enabled` | `--sleep-idle-seconds`, or no runner that may be read | Never |
| `upgrade` | SGLang older than `1.0.1`, with the readings of `/v1/loads`; or HTTP `404` or `501` from `/v1/loads` | `/v1/loads` each tick; without it, after 15 ticks |
| `runner-unreachable` | Ollama in a container or without a visible process, or a router whose child is not visible (HTTP `400` from `/slots`) | Each tick when `/metrics` answers, otherwise after 15 ticks |
| `unconfirmed` | `llamacpp` without a visible process: an option that lets the model sleep cannot be excluded | When the process becomes visible |
| `denied` | HTTP `401` or `403` from an engine known by its process or by `kind`, or a refused identification | After 15 ticks |

A refused address from `bindings` is sent as `available: false` with `limited: "denied"` and without `kind`. `127.0.0.1:8000` is then not reported, because an unrelated program may use it.

An Ollama or a router with no model loaded, no runner and no other source of readings shows zero requests and zero tokens, for as long as its list can be read.

## Transport

`enqueue()` sets `CURLOPT_PROTOCOLS_STR = "http"`, `CURLOPT_PROXY = ""`, `CURLOPT_FOLLOWLOCATION = 0L`, `CURLOPT_NOSIGNAL = 1L`, `CURLOPT_CONNECTTIMEOUT_MS = 80L` and `CURLOPT_TIMEOUT_MS = 180L`, and sends no `Authorization` or `Cookie` header. `CURLOPT_INTERFACE` binds the request to the contacted address, except for a container address on a local bridge, which is not an address of the host. `append_body()` ends a response above the limit of its path or with a NUL byte. An HTTP status received before a body failure or collection deadline still cancels a pending stop on the serving endpoint. Only a complete HTTP `200` keeps its body, and the buffer is zeroed when the body is handed over. Release and test images link the static HTTP-only `libcendele_http.a`, governed by [Link the agent with an HTTP-only libcurl build](../../adr/0010-agent-http-dependencies.md).

## Collection flow, backoff, and payload cap

Collection runs through `begin_discovery()` and `collect_discovery()` (`src/discovery/local.blood`), invoked by `begin_collection` and `collect_extra` (`src/discovery/feature.json`) inside the agent's 500 ms collection window (`src/registration/sampler.blood`).

1. `begin_discovery(tick, deadline_ns)` calls `agent_discover()`, which wakes one long-lived collector thread with `deadline = min(budget, 240 ms)`. The thread attaches the engines of the last scan, runs [socket and process checks](peers.md#inspection-flow), [selects listeners](peers.md#listener-selection) and checks identities. It sends no HTTP. A tick that arrives while it is still working is skipped.
2. `collect_discovery()` waits in `agent_discovery_ready()`. If the thread has not finished in time, it adds no service or peer, and the hardware readings continue.
3. `read_services(tick, deadline - 80 ms)` starts the requests of every due service at once and handles each answer as it arrives, so the second request of one engine never waits for another engine. Up to `24` transfers run together. Services still waiting at the deadline are unavailable for that tick; a service whose only missing part is a runner or the names keeps what it has.
4. `evidence()` updates `ServiceState` and stores it with `agent_save_service()`:
   - Available: `update_inventory()` updates names and generation, `last_seen = tick`, and the service is due on the next tick.
   - Unavailable: names clear at once. A service with a generation stays due every tick and is sent with `available = false`, no names or engines, and `missing_seconds = tick - last_seen`. A service that never had one waits `1 -> 2 -> 4` ticks and is not sent. A running engine found by its process gets a generation and its engine kind before its first reading, so it is visible while it starts. An observed service resumes the next-tick schedule even if a later retry was pending. A refusal on the default port cannot revive a generation inherited from a wildcard alias.
   - During the grace period an unavailable engine keeps its `kind` and group port. Only `vllm`, `sglang` and `tensorfold` report `coordination`. Confirmed departure releases the port.
   - A malformed response cannot establish a service. An unobserved cache has unknown listener kind; an observed one takes a known `plan.kind` when available or when its prior kind was unknown. Availability clears the pending rotation flag.
5. `collect_discovery()` budgets `40,960` bytes (`40 KiB`) for the encoded services in registration order. A service above the remaining budget loses the `buckets` of all its engines; if it is still too large it is skipped and the following ones are tried ([Subordinate model aliases with safe-name redaction and shed histogram buckets first](../../adr/0600-model-name-redaction-and-bucket-shedding.md)).

`ServiceState` is stored as JSON in at most `65,536` bytes. The largest state, eight runners with 64 slots each and 16 long names, stays below that. The native buffer is static and touches memory only as far as a state fills it.

## Metrics parsing

`parse_metrics()` (`src/discovery/metrics.blood`) reads `/metrics` line by line and skips lines exceeding `2,048` bytes.

- `process_start_time_seconds <value>`: parses a finite float in `(0.0, 99999999999.0]` into `ServiceMetrics.start`.
- Only two-field lines starting with `vllm:` whose metric name matches one of `vllm:generation_tokens_total`, `vllm:num_requests_running`, `vllm:num_requests_waiting`, `vllm:kv_cache_usage_perc`, `vllm:time_to_first_token_seconds_count`, or `vllm:time_to_first_token_seconds_bucket` are processed.
- `labels()` rejects duplicate label keys, unquoted values, values containing `"` or `\`, and any key outside `model_name`, `engine`, and `le`. `model_name` is retained only when `display_name()` accepts it (an unsafe `model_name` leaves `labels.model` empty without discarding the metric line); `engine` must parse as `u64` (omitted `engine` defaults to `"service"`); a non-empty `le` label is rejected on any metric other than `vllm:time_to_first_token_seconds_bucket` (`le=""` is accepted).
- Encountering a 17th distinct engine scope (`index >= 16`) or two conflicting valid `model_name` labels aborts the entire parse and returns empty `ServiceMetrics`.
- `vllm:kv_cache_usage_perc` accepts finite floats in `[0.0, 1.0]`; differing duplicate values mark `series.conflict = true`. The five integer-valued metrics require exact integers in `[0, 9007199254740991]` (`2^53 - 1`, `unsigned_count()`). Differing duplicate `vllm:generation_tokens_total`, `vllm:num_requests_running`, `vllm:num_requests_waiting`, or `vllm:time_to_first_token_seconds_count` values mark `series.conflict = true`.
- `accept_bucket()` accepts `le="+Inf"` (`upper_seconds: .None`) and finite positive `le` bounds up to `128` buckets per engine; duplicate bounds must carry equal counts. `complete_buckets()` sorts finite bounds ascending with `+Inf` last and requires `first_count`, at least 2 buckets, non-decreasing cumulative counts `<= first_count`, and a `+Inf` count equal to `first_count`. Any invalid or incomplete histogram clears `engine.buckets` while preserving throughput, queue, and cache readings on that engine.
- Finalization returns empty `engines` when no non-conflicted engine has at least one populated scalar field (`tokens`, `running`, `waiting`, `cache`, `first_count`). When at least one valid non-conflicted engine exists, valid engines are emitted first in appearance order followed by each conflicted engine scope with all scalar fields `.None` and empty `buckets`, so downstream overview latency/cache reads stay anchored on a healthy engine while inference withholds conflicted readings and marks service and cluster totals `partial: true`. Non-conflicted engines whose five scalar fields are all `.None` are omitted.

## Engine readers

`src/discovery/engines.blood` holds pure functions that turn one response body into the common form. They perform no I/O and keep no state of their own: history lives in the `LiveCounters` the caller passes, which `ServiceState.live` carries per service. Each Ollama or router runner has its own in `ServiceState.runners`.

| Function | Result |
|---|---|
| `identify_engine(inventory: str, server: str) -> str` | The kind that every `data[].owned_by` of a `/v1/models` body names (`vllm`, `sglang`, `tensorfold`, `llamacpp`, or `tensorrt_llm` as `trtllm`), otherwise `""`. A `Server` header of `llama.cpp` or `TensorFold` that disagrees with the owner gives `""`; the header alone identifies nothing. |
| `read_engine(kind: str, path: str, body: str, mut live: LiveCounters) -> ServiceMetrics` | The readings of one body. A path outside the table below, or a body over `262,144` bytes, gives no reading. |
| `engine_names(kind: str, body: str) -> Vec<str>` | Up to `16` unique names accepted by `display_name()`, from `data[].id`; for `llamacpp` only entries whose `status` is absent, `loaded` or `sleeping`; for `ollama` from `models[].name` of `/api/ps` in alphabetical order, where a name of three segments that starts with a registry host keeps the last two. A body over `65,536` bytes gives none. |

`ServiceMetrics` also carries `kind`; `recognised` (the body holds the kind's prefix, or decodes as the expected JSON); `counting` (which counter supplies `tokens` or `completed`, empty when none does); and, from `/v1/loads`, `version` and `limited`.

| Kind and path | `tokens` or `completed` | Running, waiting | Cache | First token |
|---|---|---|---|---|
| `vllm`, `nim-vllm`: `/metrics`, `/v1/metrics` | [Metrics parsing](#metrics-parsing) | same | same | same |
| `sglang`, `nim-sglang`: `/metrics`, `/v1/metrics` | `tokens`: `sglang:realtime_tokens_total{mode="decode"}` | `sglang:num_running_reqs`, `sglang:num_queue_reqs` | `sglang:token_usage` | `sglang:time_to_first_token_seconds` |
| `sglang`, `nim-sglang`: `/v1/loads` | none | `num_running_reqs`, `num_waiting_reqs` | `token_usage` | none |
| `tensorfold`: `/metrics` | `tokens`: `tensorfold:scheduler_tokens_total{mode="decode"}`, otherwise accumulated increases of `tensorfold:generation_tokens_total` + `tensorfold:generation_tokens_running` | `tensorfold:num_requests_running`, `tensorfold:num_requests_waiting` | `(capacity - available - reclaimable) / capacity` of `tensorfold:kv_pool_*_tokens{pool="main"}` | `tensorfold:time_to_first_token_seconds` |
| `llamacpp`, `ollama`: `/slots` | `tokens`: accumulated increases of `next_token[0].n_decoded` | slots with `is_processing`; no waiting | none | none |
| `ollama`: `/metrics` | `completed`: `ollama_completion_tokens_total` | `ollama_requests_running`, `ollama_requests_waiting` | none | `ollama_time_to_first_token_seconds` |
| `trtllm`: `/prometheus/metrics` | `completed`: `trtllm_generation_tokens_total` | `trtllm_num_requests_running`, `trtllm_num_requests_waiting` | `trtllm_kv_cache_utilization` | `trtllm_time_to_first_token_seconds` |

`completed` counts tokens of finished requests only, so it never appears as `tokens`. A reading the body does not give is `.None`, never zero. `read_engine()` gives every kind other than vLLM one engine with scope `service`. An Ollama or a router with several runners has one engine per runner, with scopes `1`, `2` and so on; beyond `8` runners one more scope without readings marks the totals partial.

Prometheus bodies of kinds other than vLLM follow these rules:

- The body must end with a newline. One line of a listed metric that exceeds `2,048` bytes, has malformed labels or has a value that is not a number discards the whole body, as do two safe model names that differ or more than `4,096` listed samples. Lines of other metrics and other prefixes are ignored.
- A count that is not an exact integer in `[0, 2^53 - 1]`, a cache fraction outside `[0.0, 1.0]`, or two values for the same reading withholds that reading alone.
- Labels are closed for `tensorfold`, `ollama` and `trtllm`: a label the engine does not document withholds the reading it marks. SGLang accepts operator-defined labels and never keeps their values.
- SGLang and TensorRT-LLM `dp_rank` series are parts of one engine: counts add and the fullest cache is shown. Within a `dp_rank`, the series with the lowest `pp_rank`, then `tp_rank`, counts.
- An SGLang gauge or token counter with a non-empty `priority` label is a share of the `priority=""` total and is skipped. First-token series have no such total, because each request is recorded under its own priority, so they add across `priority`, `is_streaming` and operator-defined labels.
- TensorRT-LLM repeats gauges per `pid`. Copies that agree give the reading; copies that differ withhold it.
- The model name comes from the `model_name` label, or for TensorFold from `model` on `tensorfold:server_info`. TensorFold's start time is `tensorfold:process_start_time_seconds`. Its `kv_cache_usage_perc` describes single streams and is not read.

Accumulated counters:

- The first body sets the starting point and gives `0`. The counter never falls. Beyond `2^53 - 1` it is withheld.
- A slot adds the growth of `n_decoded` while `id` and `id_task` stay the same, and the full `n_decoded` when another task holds it. Tokens produced between the last read of a request and its release are not seen.
- A slot body is refused without touching the history when it is not a list of `1` to `256` slots with unique `id`, has more than `64` slots in progress, or has a slot in progress without `id_task`, without exactly one `next_token` entry, or with `n_decoded` above `2^31 - 1`.
- When the TensorFold sum falls, as after a cancelled request, `tokens` is withheld for that read and counting resumes from the lower sum. The two parts are written microseconds apart, so a request that finishes in between can add one false increase.

`/v1/loads` gives `limited = "metrics-off"` when `version` is `1.0.1` or later, and `limited = "upgrade"` when it is older, a pre-release of `1.0.1`, or unreadable. Before `1.0.1` an SGLang `/metrics` read stalls token streaming, so `upgrade` means `/metrics` must not be requested. `process_start_time` supplies `ServiceMetrics.start`. More than `16` ranks discard the body.

## Model naming and generation rotation

Inventory filtering and run tracking live in `src/discovery/inventory.blood`.

- `due_inventory()` asks for the names of an available service when at least one condition holds: `state.refresh_at <= tick` (`15`-tick cadence after each refresh), `metrics.model != state.model`, or `changed_run()` is true.
- `model_names(metrics.model, body)` puts safe `metrics.model` first and decodes `ModelInventory { data: Vec<ModelCard { id: str }> }`. When `metrics.model` is non-empty, `/v1/models` aliases are accepted only if `inventory.data` contains an entry matching `metrics.model`; otherwise all inventory entries are ignored and `[metrics.model]` is returned. Up to `16` unique names passing `display_name()` are retained. When `metrics.kind` is `ollama` or `llamacpp`, `update_inventory()` takes the names from `engine_names()` instead.
- `display_name()` requires `safe_label(text, "._-/:", 160)` and rejects `..`, `:/`, more than one `/`, empty segments, segments starting with `.`, `-`, `:`, or `_`, case-insensitive prefixes `sk-`, `hf_`, `ghp_`, `github_pat_`, `eyj`, `bearer`, substrings `secret`, `password`, `token`, `api_key`, `api-key`, `apikey`, suffixes `.pem` and `.key`, and runs of `32` or more consecutive ASCII alphanumeric characters.
- `changed_run()` and `update_inventory()` rotate `ServiceState.generation` on first discovery (`generation.is_empty()`), any missed tick (`last_seen + 1 != tick`), any change in `process_start_time_seconds` (`state.start != metrics.start`), a canonical model change when both compared names are non-empty (`!metrics.model.is_empty() && !state.canonical.is_empty() && metrics.model != state.canonical`, or on refresh when `!canonical.is_empty() && !state.canonical.is_empty() && canonical != state.canonical`; filling an empty stored canonical name does not rotate the generation), a different `kind` or `counting` when both compared values are non-empty, or a per-scope counter decrease (`tokens`, `completed` or `first_count`). Adding aliases while `names[0]` stays unchanged preserves the generation.
- [Confirmed departure](#confirmed-departure) sets `fresh_generation` for the lifetime of the binding. The first available reading rotates, including after an unavailable return. On a subsequent handoff even an unavailable service replaces an inherited start-based identifier while preserving the outage duration.
- A rotated generation is `"start-<start>"` when `!rotated`, `!fresh_generation` and `metrics.start` is non-empty and differs from `state.start`, or a 32-character lowercase hex `agent_run_id()` (`16` bytes from `RAND_bytes` in `src/discovery/native/discovery.c`) otherwise—including when [listener selection](peers.md#listener-selection) retires observed history, the engine's process or socket changes, or a runner is added, replaced or removed (`ServiceRead.rotated`), guaranteeing a replacement listener sharing an identical `process_start_time_seconds` never reuses the prior endpoint generation. An idle restart with unchanged start indicator, counters, and model across contiguous ticks is unobservable and keeps the active generation.

## Hub Served models panel

`discovery_panel()` (`src/discovery/panel.blood`, hooked on `detail_panels` in `src/discovery/feature.json`) and `src/discovery/assets/discovery.js` + `src/discovery/assets/discovery.css` render `<section data-discovery="$spark"><h2>Served models</h2>...` on Spark detail (`GET /sparks/{agentId}`).

- Server-side rendering skips agents where `contact_lapsed(agent.id)` is true or `agent.latest` is absent.
- Browser updates listen to `cendele:snapshot`, `cendele:history`, and `cendele:selection`; in live mode (`state.history?.selected == null`) the panel reads `agent.latest` and skips agents with no reading or `agent.age_ms >= 1000`, and in historical mode it reads `state.history.point(agent.id, slot)?.observation`.
- The panel stays `hidden` when no qualifying agent has a reading. When at least one qualifying agent has a reading and zero services exist, the empty `<ul>` reveals `No inference engine detected.`.
- Each service card displays `<agent.name> · <engine> · <service.endpoint>`, where the browser takes `<engine>` from [`window.cendele.engineLabel(kind)`](../inference/panel.md) and shows `Unknown engine` for a refused address, with `data-service="available"` or `"missing"` and a status label:
  - `available == true` with names: `service.names` joined by `" · "`.
  - `available == true` with empty `names`: `Model name unavailable`.
  - `available == false` with `limited == "denied"`: `Engine not identified`.
  - `available == false` with `(missing_seconds ?? 3) < 3`: `Waiting for metrics`.
  - `available == false` with `(missing_seconds ?? 3) >= 3`: `Service unavailable`.
- A service with `limited` adds one `[data-limited]` sentence that says what is missing and which option, version or setting gives it (`limits` in `src/discovery/assets/discovery.js`).

## Limits

- `/etc/cendele/agent.json`: regular file (`O_NOFOLLOW`), max `4,096` bytes; `> 7` entries in `bindings` discard all configured bindings; `coordination_port` valid range `1..=65535` (default `29501`).
- Services: `MAX_SERVICES = 8`, configured first; an address on a coordination port receives no HTTP request. Runners: `8` per service.
- HTTP timeouts and budgets: `80 ms` connect timeout, `180 ms` request timeout, `240 ms` for the checks before HTTP, and all requests end `80 ms` before the deadline of the `500 ms` collection window. `24` transfers at once.
- HTTP response caps: `65,536` bytes (`64 KiB`) for `/v1/models` and `/api/ps`, `262,144` bytes (`256 KiB`) for every other path, NUL bytes rejected, HTTP `200` only, no redirects, no proxies, no credentials.
- [Engine reader](#engine-readers) bounds: `262,144` bytes per body, `4,096` listed samples, `256` slots with `64` in progress, `16` SGLang ranks in `/v1/loads`.
- Parser bounds: `2,048` bytes per `/metrics` line, `16` engine scopes per endpoint, `128` buckets per engine, counts `<= 9,007,199,254,740,991` (`2^53 - 1`), `process_start_time_seconds` in `(0, 99999999999]`.
- Inventory and payload bounds: `16` display names per service (`<= 160` bytes each), `15`-tick inventory refresh interval, `15` ticks between questions to a refused or limited engine, `1 -> 2 -> 4`-tick backoff for unseen services, `1 Hz` polling for seen services, `65,536`-byte `ServiceState` per service, `40,960`-byte (`40 KiB`) `Observation.services` JSON cap shedding buckets before skipping services.
- Panel thresholds: `< 3 s` missing renders `Waiting for metrics`; `>= 3 s` renders `Service unavailable`; live panel hides readings when `contact_lapsed` (SSR) or `agent.age_ms >= 1000` (browser).

## Decisions

- [Remove a service from live views after 30 seconds of confirmed absence](../../adr/0017-confirm-service-departure.md)
- [Find engines from their processes and identify them before reading](../../adr/0013-engine-discovery.md)
- [Link the agent with an HTTP-only libcurl build](../../adr/0010-agent-http-dependencies.md)
- [Subordinate model aliases with safe-name redaction and shed histogram buckets first](../../adr/0600-model-name-redaction-and-bucket-shedding.md)
