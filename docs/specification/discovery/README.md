# Discovery
[System specification](../README.md)

Read this for how a Spark agent discovers local vLLM endpoints, parses metrics and model inventories, inspects local coordination peers, and surfaces discovered services on the Hub. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

Local vLLM binding allowlist loading, bounded local HTTP `/metrics` and `/v1/models` scraping, Prometheus series parsing, safe model naming, service generation tracking, observed local interface addresses, coordination-peer socket diagnostics, inference engine process, address and worker discovery, and the Hub's `Served models` panel.

## How it behaves

- At startup the agent loads [allowed serving endpoints](models.md#local-binding-allowlist-and-transport). Each tick, [listener selection](peers.md#listener-selection) chooses the first eligible binding for each shared wildcard listener, preserves independent listeners and decides which reads are due before HTTP begins. The selected binding inherits an ongoing wildcard outage without leaving a warning on the displaced binding.
- One bounded HTTP `GET /metrics` read per due endpoint supplies both discovery labels and typed engine counters (withholding all readings on any engine scope with conflicting duplicate scalar series—returning no service if no valid engine remains, or appending empty conflicted scopes after valid siblings so healthy latency/cache readings stay primary while downstream totals remain marked partial—while clearing only invalid histogram buckets), while `/v1/models` refreshes every 15 ticks or on observed change; unsafe or unverified names are filtered out, generations rotate on restarts, resets, model changes, or missed ticks, and overflowing `Observation.services` payloads shed histogram buckets before dropping services ([Local models and metrics](models.md)).
- [Engine readers](models.md#engine-readers) turn one body of vLLM, SGLang, TensorFold, llama.cpp, Ollama, TensorRT-LLM or NIM into the same readings, keep tokens counted at the end of a request apart from live tokens, and give nothing from a malformed body.
- Each tick refreshes active local interface addresses, verifies known coordination sockets directly on non-refresh ticks, runs periodic netlink dumps to find new peers or recover from incomplete lookups, and re-reads the names of known workers when `peer_count > 0` ([Coordination peer and worker checks](peers.md)).
- Every four ticks a bounded [process scan](peers.md#process-scan) recognises engine start commands, matches each one to a listener that belongs to it, and collects the coordination ports of start commands. The resulting candidates stay inside the agent; HTTP reads use the allowed bindings.
- Missing, denied, malformed, slow, or withdrawn endpoints never suppress hardware readings or independent local bindings; the Hub `Served models` panel hides when contact lapses and renders `Waiting for metrics`, `Service unavailable`, `Model name unavailable`, or `No local vLLM service detected.` from current availability ([Local models and metrics](models.md)).

## Where to change it

| Change | Start in |
|---|---|
| Discovery package manifest, FFI symbols, and Hub/agent hook wiring | `src/discovery/package.blood`, `src/discovery/feature.json`, `src/discovery/discovery.ffi` |
| Startup allowlist loading, collection budget, peer parsing, and 40 KiB service capping | `src/discovery/local.blood` |
| Model inventory refresh, safe display-name filtering, and service generation rotation | `src/discovery/inventory.blood` |
| vLLM `/metrics` parsing, label validation, and histogram bucket checks | `src/discovery/metrics.blood` |
| Metric names, labels and body formats of every other inference engine, engine identification and accumulated token counters | `src/discovery/engines.blood` |
| Native `/etc/cendele/agent.json` reading, local libcurl scraping, and random run IDs | `src/discovery/native/discovery.c`, `src/discovery/native/discovery.h` |
| Listener selection, retry eligibility, cache ownership and rotation before HTTP | `src/discovery/native/listeners.c`, `src/discovery/native/discovery.h` |
| Interface address collection, netlink socket diagnostics, coordination ports and peer labels | `src/discovery/native/peers.c` |
| Engine names, start-command options, listener and address selection rules | `src/discovery/native/candidates.c`, `src/discovery/native/discovery.h` |
| Bounded `/proc` reads, process identity and the candidate list | `src/discovery/native/processes.c` |
| Hub server-rendered `Served models` panel and live browser updates | `src/discovery/panel.blood`, `src/discovery/assets/discovery.js`, `src/discovery/assets/discovery.css` |

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Local models and metrics](models.md) | `src/discovery/local.blood`, `src/discovery/inventory.blood`, `src/discovery/metrics.blood`, `src/discovery/engines.blood`, `src/discovery/panel.blood`, `src/discovery/native/discovery.c`, `src/discovery/native/listeners.c`, `src/discovery/native/discovery.h`, `src/discovery/assets/discovery.js`, `src/discovery/assets/discovery.css` | `tests/native/discovery/listeners.c`, `tests/blood/discovery/agent/inventory_tests.blood`, `tests/blood/discovery/agent/metrics_tests.blood`, `tests/blood/discovery/agent/engines_tests.blood`, `tests/blood/discovery/hub/service_tests.blood`, `tests/cases/FIND-01.py`, `tests/live/FIND-01.py` |
| [Coordination peer and worker checks](peers.md) | `src/discovery/local.blood`, `src/discovery/native/peers.c`, `src/discovery/native/candidates.c`, `src/discovery/native/processes.c`, `src/discovery/native/listeners.c`, `src/discovery/native/discovery.h` | `tests/native/discovery/candidates.c`, `tests/native/discovery/listeners.c`, `tests/cases/FIND-01.py` |

Product contract: [Discover locally served vLLM models without host administration](stories/models.md). Run commands: [Verification playbook](../../agents/verify.md).

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| Model names are bounded, deduplicated, subordinate to permitted `/metrics` labels, and stripped of paths, URLs, and secret-like strings | Run `python scripts/check.py FIND-01` | `tests/blood/discovery/agent/inventory_tests.blood` (`"inventory is bounded, deduplicated and subordinate to permitted metric labels"`), `tests/cases/FIND-01.py::main` |
| Adding aliases preserves the service generation; model replacement, counter reset, process start change, or a missed tick rotates it | Run `python scripts/check.py FIND-01` and `python scripts/live.py FIND-01` | `tests/blood/discovery/agent/inventory_tests.blood` (`"aliases keep a generation, model change, reset, restart and gaps rotate it"`), `tests/cases/FIND-01.py::main`, `tests/live/FIND-01.py::main` |
| Typed engine zeroes, cache fractions, and cumulative open-ended buckets parse cleanly; malformed, unsupported, or conflicting duplicate scalar series cannot invent or survive on an engine while conflicted scopes alongside healthy siblings mark downstream totals partial, and invalid histograms preserve throughput | Run `python scripts/check.py FIND-01` and `python scripts/check.py RATE-01` | `tests/blood/discovery/agent/metrics_tests.blood` (`"vLLM engines and classic histogram retain typed zero, fractions and open bucket"`, `"malformed and unsupported series cannot introduce a service"`, `"a bad histogram does not erase throughput"`, `"conflicting first-token counts clear the conflicted engine and keep partial coverage visible"`), `tests/cases/RATE-01.py` (`Performance.test_cleared_conflicted_engine_marks_service_and_cluster_totals_partial`) |
| A slot reused by another task neither loses nor repeats tokens, an accumulated counter never falls, finish-time counts appear only as `completed`, a reading an engine does not give stays absent, and a malformed body gives no partial reading | Build the `agent-check` target with `ROLE=agent` and `TESTING=1` | `tests/blood/discovery/agent/engines_tests.blood` |
| Local requests stay inside the allowed local bindings without redirects or inference credentials, deduplicate same-family and dual-stack wildcard listeners without suppressing address-specific or `IPV6_V6ONLY = 1` independent listeners or leaving stale outage warnings when preferred bindings change, and endpoint faults never suppress hardware readings or other local bindings | Run `python scripts/check.py FIND-01` and `python scripts/live.py FIND-01` | `tests/cases/FIND-01.py::main`, `tests/live/FIND-01.py::main` |
| Missing metrics clear visible names immediately, display `Waiting for metrics` before three seconds and `Service unavailable` from three seconds, escape HTML, and display `Model name unavailable` when an available service has no safe name | Run `python scripts/check.py FIND-01` and `python scripts/live.py FIND-01` | `tests/blood/discovery/hub/service_tests.blood` (`"missing metrics suppress names immediately and warn only from three seconds"`), `tests/cases/FIND-01.py::main`, `tests/live/FIND-01.py::main` |
| Coordination socket and local worker signals appear only while live, and stable worker detection rechecks known workers without reading unrelated process names | Run `python scripts/check.py FIND-01` | `tests/cases/FIND-01.py::main` |
| A coordination port given only in a start command is watched, and its peers carry the engine of the local worker | Run `python scripts/check.py FIND-01` | `tests/native/discovery/candidates.c`, `tests/cases/FIND-01.py::verify_native_decisions` |
| Only an address that belongs to a recognised engine becomes a candidate, including from another network namespace, and no text of a start command survives parsing | Run `python scripts/check.py FIND-01` | `tests/native/discovery/candidates.c`, `tests/cases/FIND-01.py::verify_native_decisions` |
| When a specific listener moves, its replacement cannot inherit its counters. A shared listener retains its outage on the fallback binding. Duplicate bindings without a cached service leave the retry schedule intact. | Run `python scripts/check.py FIND-01` | `tests/native/discovery/listeners.c`, `tests/cases/FIND-01.py::verify_listener_transitions_and_backoff`, `tests/cases/FIND-01.py::verify_reuseport_and_interface_switch` |
| An incomplete listener dump withdraws peers while preserving established listener deduplication. | Exceed the IPv6 row limit on a configured port with a connected worker. Check distinct services during failure and peer recovery after the listeners close. | `tests/native/discovery/listeners.c`, `tests/cases/FIND-01.py::verify_dual_stack_dedup` |

## Surface

| Entry point | Authorization | Side effects | Response |
|---|---|---|---|
| `/etc/cendele/agent.json` | Local host file read at agent startup (`O_NOFOLLOW`, regular file, max `4,096` bytes) | Adds up to 7 local IP/port bindings and optionally overrides `coordination_port` (default `29501`) | Missing, symlink, non-regular, invalid, or oversized files leave default `127.0.0.1:8000` and port `29501`; more than 7 `bindings` entries discard all configured bindings |
| Local `GET /metrics` (agent outbound HTTP to allowed local bindings) | None (sends no `Authorization` or `Cookie` headers; disables proxies and redirects) | Updates per-binding metrics, generation state, and unseen-binding backoff in agent memory | HTTP `200` up to `262,144` NUL-free bytes parsed for `process_start_time_seconds` and six `vllm:*` metrics; other statuses or faults clear the read buffer |
| Local `GET /v1/models` (agent outbound HTTP to allowed local bindings) | None (sends no `Authorization` or `Cookie` headers; disables proxies and redirects) | Refreshes cached safe display names in agent memory every 15 ticks or on observed change | HTTP `200` JSON up to `65,536` NUL-free bytes decoded for `data[].id`; failures keep any safe `/metrics` `model_name` |

Browser routes, static assets, wire interfaces, and browser events that surface Discovery data are owned by [Access](../access/README.md#surface) (`GET /`, `GET /assets/discovery.css`, `GET /assets/discovery.js`), [Registration](../registration/README.md#surface) (`GET /sparks/{agentId}`, `POST /api/v1/reports`, `GET /api/v1/snapshot`, `cendele:snapshot`), and [History](../history/README.md#surface) (`cendele:history`, `cendele:selection`).

## Architectural decisions

- [Discover serving endpoints from bounded local evidence](../../adr/0005-bounded-local-discovery.md)
- [Link the agent with an HTTP-only libcurl build](../../adr/0010-agent-http-dependencies.md)
- [Subordinate model aliases with safe-name redaction and shed histogram buckets first](../../adr/0600-model-name-redaction-and-bucket-shedding.md)

## Topics

- [Local models and metrics](models.md): Local binding allowlist, bounded HTTP scraping, metrics parsing, safe model naming, generation rotation, 40 KiB capping, and Hub panel rendering.
- [Coordination peer and worker checks](peers.md): Interface address collection, netlink socket inspection, wildcard-listener deduplication, engine processes and their addresses, coordination ports and worker kinds.
