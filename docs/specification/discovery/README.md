# Discovery
[System specification](../README.md)

Read this for how a Spark agent finds the inference engines running on its machine, identifies them before reading them, reads their models and counters, inspects local coordination peers, and surfaces the services on the Hub. Terms are in the [glossary](../../../GLOSSARY.md); the decisions that govern this capability are listed under `Architectural decisions`.

## What it owns

The addresses the agent may contact, engine identity, local HTTP reads of every supported engine, response parsing, safe model naming, service generation tracking, observed local interface addresses, coordination-peer socket diagnostics, inference engine process, address and worker discovery, and the Hub's `Served models` panel.

## How it behaves

- The agent contacts [the addresses the operator configured, `127.0.0.1:8000`, and the addresses of engines it found](models.md#allowed-addresses), at most eight services with the configured ones first. Everything it keeps belongs to the endpoint, so engines come and go without disturbing each other.
- [Identity](models.md#identity) comes before reading. A recognised process, an `owned_by` answer or a configured `kind` names the engine; until then only `GET /v1/models` is sent, and only to a configured address.
- Each engine has a [closed list of requests](models.md#requests-by-engine) that never clears its statistics, wakes or loads a model, or stalls its answers. An engine that gives less says why in `limited`.
- Requests of all services run at the same time and end before the report is due. Missing, denied, malformed, slow or withdrawn engines never suppress hardware readings or another service.
- [Engine readers](models.md#engine-readers) turn one body of vLLM, SGLang, TensorFold, llama.cpp, Ollama, TensorRT-LLM or NIM into the same readings, keep tokens counted at the end of a request apart from live tokens, and give nothing from a malformed body. Conflicting series withhold the affected vLLM engine and mark totals partial.
- Names refresh every 15 ticks or on observed change, unsafe names are filtered out, generations rotate on restarts, resets, model changes, replaced engines or runners and missed ticks, and an oversized report sheds histogram buckets before services ([Model naming and generation rotation](models.md#model-naming-and-generation-rotation)).
- Every four ticks a bounded [process scan](peers.md#process-scan) recognises engine start commands, matches each one to a listener that belongs to it, and collects the coordination ports of start commands. No text of a command leaves the parser.
- [Listener selection](peers.md#listener-selection) chooses the first eligible binding for each shared wildcard listener, preserves independent listeners and decides which reads are due before HTTP begins. The selected binding inherits an ongoing wildcard outage without leaving a warning on the displaced binding.
- Known coordination connections and workers are checked every tick, and new ones are searched for as often as a group is likely ([Coordination peer and worker checks](peers.md)).
- Spark detail shows each service with its engine, its models or its state, and what would enable missing readings ([Hub Served models panel](models.md#hub-served-models-panel)).
- After [30 seconds of confirmed absence](models.md#confirmed-departure), the agent reports the stopped address separately until rediscovery or eviction. A running engine with missing metrics stays visible.

## Where to change it

| Change | Start in |
|---|---|
| Discovery package manifest, FFI symbols, and Hub/agent hook wiring | `src/discovery/package.blood`, `src/discovery/feature.json`, `src/discovery/discovery.ffi` |
| Startup configuration, collection budget, the request loop, peer parsing, and 40 KiB service capping | `src/discovery/local.blood` |
| Which engine an address runs, which paths it is asked and when, and the `limited` reasons | `src/discovery/requests.blood` |
| Model inventory refresh, safe display-name filtering, and service generation rotation | `src/discovery/inventory.blood` |
| vLLM `/metrics` parsing, label validation, and histogram bucket checks | `src/discovery/metrics.blood` |
| Metric names, labels and body formats of every other inference engine, engine identification and accumulated token counters | `src/discovery/engines.blood` |
| Native `/etc/cendele/agent.json` reading, the collector thread, the list of permitted paths, local HTTP transfers, and random run IDs | `src/discovery/native/discovery.c`, `src/discovery/native/discovery.h` |
| Places of services, engines and runners attached to them, listener selection, retry eligibility, cache ownership and rotation before HTTP | `src/discovery/native/listeners.c`, `src/discovery/native/discovery.h` |
| Interface addresses, listener identity, netlink socket diagnostics and their cadence, coordination ports and peer labels | `src/discovery/native/peers.c` |
| Engine names, start-command options, listener and address selection rules | `src/discovery/native/candidates.c`, `src/discovery/native/discovery.h` |
| Bounded `/proc` reads, process identity and the candidate list | `src/discovery/native/processes.c` |
| Hub server-rendered `Served models` panel and live browser updates | `src/discovery/panel.blood`, `src/discovery/assets/discovery.js`, `src/discovery/assets/discovery.css` |

## Source and verification

| Behavior | Implementation | Tests |
|---|---|---|
| [Local models and metrics](models.md) | `src/discovery/local.blood`, `src/discovery/requests.blood`, `src/discovery/inventory.blood`, `src/discovery/metrics.blood`, `src/discovery/engines.blood`, `src/discovery/panel.blood`, `src/discovery/native/discovery.c`, `src/discovery/native/listeners.c`, `src/discovery/native/discovery.h`, `src/discovery/assets/discovery.js`, `src/discovery/assets/discovery.css` | `tests/native/discovery/listeners.c`, `tests/blood/discovery/agent/requests_tests.blood`, `tests/blood/discovery/agent/inventory_tests.blood`, `tests/blood/discovery/agent/metrics_tests.blood`, `tests/blood/discovery/agent/engines_tests.blood`, `tests/blood/discovery/hub/service_tests.blood`, `tests/cases/FIND-01.py`, `tests/cases/FIND-02.py`, `tests/live/FIND-01.py`, `tests/live/FIND-02.py` |
| [Coordination peer and worker checks](peers.md) | `src/discovery/local.blood`, `src/discovery/native/peers.c`, `src/discovery/native/candidates.c`, `src/discovery/native/processes.c`, `src/discovery/native/listeners.c`, `src/discovery/native/discovery.h` | `tests/native/discovery/candidates.c`, `tests/native/discovery/listeners.c`, `tests/cases/FIND-01.py`, `tests/cases/FIND-02.py` |

Product contract: [Discover locally served models without host administration](stories/models.md). Run commands: [Verification playbook](../../agents/verify.md).

## Outcomes to preserve

| Outcome | How to check it | Proving test |
|---|---|---|
| No request reaches an address before its engine is known, except `GET /v1/models` at a configured one, and no path that changes an engine is ever requested, including after a refusal, a malformed answer or another engine taking the address | Run `python scripts/check.py FIND-02`, whose engines log every connection and request | `tests/blood/discovery/agent/requests_tests.blood`, `tests/cases/FIND-02.py::verify_allowed_addresses`, `tests/cases/FIND-02.py::verify_limited_engines` |
| Engines on any port, in containers and behind published ports appear with their kind and names, while unrelated listeners and containers receive nothing | Run `python scripts/check.py FIND-02` | `tests/cases/FIND-02.py::verify_every_engine_is_found`, `tests/cases/FIND-02.py::verify_containers` |
| Adding, stopping, replacing or slowing one engine or runner leaves the readings, counters and generation of the others unchanged | Run `python scripts/check.py FIND-02` | `tests/native/discovery/listeners.c`, `tests/cases/FIND-02.py::verify_runners`, `tests/cases/FIND-02.py::verify_every_engine_is_found` |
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
| Stopping an engine removes its live cards after the grace period, preserves historical readings and starts a fresh count on return | Run FIND-01 and FIND-02 against a local service, configured ports and containers | `tests/blood/discovery/agent/requests_tests.blood`, `tests/cases/FIND-02.py`, `tests/live/FIND-01.py`, `tests/live/FIND-02.py` |

## Surface

| Entry point | Authorization | Side effects | Response |
|---|---|---|---|
| `/etc/cendele/agent.json` | Local host file read at agent startup (`O_NOFOLLOW`, regular file, max `4,096` bytes) | Adds up to 7 local `{ip, port, kind}` bindings, `kind` optional, and optionally overrides `coordination_port` (default `29501`) | Missing, symlink, non-regular, invalid, or oversized files leave default `127.0.0.1:8000` and port `29501`; more than 7 `bindings` entries discard all configured bindings |
| Local `GET` to an engine ([paths by engine](models.md#requests-by-engine)) | None (sends no `Authorization` or `Cookie` headers; disables proxies and redirects) | Updates per-service readings, names, identity and generation in agent memory; changes nothing in the engine | HTTP `200` up to `65,536` bytes for `/v1/models` and `/api/ps` and `262,144` for other paths, NUL-free; other answers give a `limited` reason or an outage |

Browser routes, static assets, wire interfaces, and browser events that surface Discovery data are owned by [Access](../access/README.md#surface) (`GET /`, `GET /assets/discovery.css`, `GET /assets/discovery.js`), [Registration](../registration/README.md#surface) (`GET /sparks/{agentId}`, `POST /api/v1/reports`, `GET /api/v1/snapshot`, `cendele:snapshot`), and [History](../history/README.md#surface) (`cendele:history`, `cendele:selection`).

## Architectural decisions

- [Remove a service from live views after 30 seconds of confirmed absence](../../adr/0017-confirm-service-departure.md)
- [Find engines from their processes and identify them before reading](../../adr/0013-engine-discovery.md)
- [Link the agent with an HTTP-only libcurl build](../../adr/0010-agent-http-dependencies.md)
- [Subordinate model aliases with safe-name redaction and shed histogram buckets first](../../adr/0600-model-name-redaction-and-bucket-shedding.md)

## Topics

- [Local models and metrics](models.md): Local binding allowlist, bounded HTTP scraping, metrics parsing, safe model naming, generation rotation, 40 KiB capping, and Hub panel rendering.
- [Coordination peer and worker checks](peers.md): Interface address collection, netlink socket inspection, wildcard-listener deduplication, engine processes and their addresses, coordination ports and worker kinds.
