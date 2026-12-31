# Discover locally served models without host administration
[Discovery](../README.md) · [User stories](../../stories.md)

Product contract for automatic engine and model discovery, inventory refresh, safe display naming, service-loss isolation, and coordination-peer detection on registered Sparks.

## User Stories

### Discover local services and model changes

#### FIND-01 — Find running models

**Story.** As the administrator, I want Cendelë to discover the models on registered Sparks and notice when they change, so that I can follow the active workload without maintaining a list.

- **AC1:** Given a registered Spark running a local model service on an allowed local address, when the service starts and later adds an alias for the same model, then the model appears automatically without entering its name, the alias appears alongside it under the same service run, and routine inventory refreshes do not trigger an extra metrics read.
- **AC2:** Given a discovered local model service on a registered Spark, when the running model is replaced with a different model, then the dashboard replaces the old visible names with the new model promptly under a new service run without leaving stale names visible.
- **AC3:** Given a local model service whose model list is denied, redirected, malformed, oversized, or contains sensitive paths or secrets, when the agent inspects the service, then unverified or sensitive text is never shown or logged, a safe model name from permitted service readings stays visible when available, and an available service with no safe name displays "Model name unavailable".
- **AC4:** Given a registered Spark reporting hardware readings alongside one or more local model services, when a service rejects access, redirects, returns malformed or oversized data, times out, or stops responding, then its stale names and metrics clear immediately, "Waiting for metrics" appears before three seconds and "Service unavailable" appears from three seconds while the Spark's hardware readings and other services continue. A running service keeps its warning. After 30 seconds of confirmed absence the service leaves live views, including at the default address and at addresses I configured.
- **AC5:** Given a Spark with allowed local service addresses and a coordination port, when the agent checks for local models, then it contacts only those allowed local service addresses without following redirects or sending credentials, deduplicates shared wildcard listeners (including dual-stack IPv6 listeners) without suppressing independent listeners on the same port, ignores unsupported, malformed, or conflicting duplicate service measurements, and keeps valid throughput even when latency buckets are unusable.
- **AC6:** Given a registered Spark with an active coordination connection and a local worker process, when the worker stays active and later exits or the connection closes, then the agent reports the connection and worker status only while live without repeatedly scanning unrelated processes, and removes the worker and connection signals once withdrawn.
- **AC7:** Given a service reachable at several local addresses, when its preferred address changes during an outage, then the dashboard keeps a single warning for the service without restarting the wait. When a separate service takes over an address, its throughput excludes the previous service’s counters.

#### FIND-02 — Recognise any engine by itself

**Story.** As the administrator, I want each running engine found and named without configuration, so that I can follow whatever my Sparks serve.

- **AC1:** Given a registered Spark, when vLLM, SGLang, TensorFold, llama.cpp, Ollama or TensorRT-LLM starts there on any port its start command names, directly or in a container, then it appears on the Spark's page with its engine name and its models without any configuration.
- **AC2:** Given engines and unrelated programs on the same Spark, when the agent looks for engines, then it contacts only addresses that belong to a recognised engine, that I configured, or the standard `127.0.0.1:8000`. It asks an address only for its model list until the engine is known and its answer fits, so a program that already holds the port of a starting engine receives that one question at most every fifteen seconds. It stops asking an address that names no engine except for an occasional retry, and never shows, logs or sends text from a start command.
- **AC3:** Given a running engine, when it is monitored, refuses a request, answers with something unexpected or is replaced by another engine at the same address, then monitoring never clears its statistics, wakes or loads a model, interrupts its answers or generates tokens.
- **AC4:** Given several engines and models on one Spark, when one of them stops, slows down or is replaced, then the others keep their readings and counts without interruption, and the replacement starts its own count. A return during the 30-second wait cancels removal. A service that returns later appears automatically with a fresh count.
- **AC5:** Given an engine started without its metrics, with a sleeping model, or in a version that cannot be read safely, when it is found, then it appears with what it exposes and a sentence that names the option, version or setting that gives the rest.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| FIND-01 | AC1 | `tests/cases/FIND-01.py::main`; `tests/live/FIND-01.py::main` (disposable loopback fixture in Chromium: initial model and alias alongside fresh hardware); `tests/blood/discovery/agent/inventory_tests.blood` (`"aliases keep a generation, model change, reset, restart and gaps rotate it"`); `tests/blood/discovery/agent/metrics_tests.blood` (`"vLLM engines and classic histogram retain typed zero, fractions and open bucket"`) |
| FIND-01 | AC2 | `tests/cases/FIND-01.py::main`; `tests/live/FIND-01.py::main` (disposable loopback fixture in Chromium: model replacement clears prior names); `tests/blood/discovery/agent/inventory_tests.blood` (`"aliases keep a generation, model change, reset, restart and gaps rotate it"`) |
| FIND-01 | AC3 | `tests/cases/FIND-01.py::main`; `tests/live/FIND-01.py::main` (disposable loopback fixture in Chromium: private inventory entries never appear); `tests/blood/discovery/agent/inventory_tests.blood` (`"inventory is bounded, deduplicated and subordinate to permitted metric labels"`); `tests/blood/discovery/hub/service_tests.blood` (`"missing metrics suppress names immediately and warn only from three seconds"`) |
| FIND-01 | AC4 | `tests/cases/FIND-01.py::main`; `tests/live/FIND-01.py::main` (disposable loopback fixture in Chromium: Spark detail shows `Service unavailable` at `missing_seconds >= 3` while hardware readings continue, removes the stopped service and shows its return), `tests/blood/discovery/agent/requests_tests.blood`, `tests/cases/FIND-02.py::verify_allowed_addresses`; `tests/blood/discovery/hub/service_tests.blood` (`"missing metrics suppress names immediately and warn only from three seconds"`) |
| FIND-01 | AC5 | `tests/native/discovery/listeners.c`, `tests/cases/FIND-01.py::main`, `tests/cases/FIND-01.py::verify_dual_stack_dedup`; `tests/blood/discovery/agent/metrics_tests.blood` (`"malformed and unsupported series cannot introduce a service"`, `"a bad histogram does not erase throughput"`, `"conflicting first-token counts clear the conflicted engine and keep partial coverage visible"`) |
| FIND-01 | AC6 | `tests/cases/FIND-01.py::main`, `tests/cases/FIND-01.py::verify_dual_stack_dedup` |
| FIND-01 | AC7 | `tests/native/discovery/listeners.c`, `tests/cases/FIND-01.py::verify_reuseport_and_interface_switch`, `tests/cases/FIND-01.py::verify_listener_transitions_and_backoff` |
| FIND-02 | AC1 | `tests/native/discovery/candidates.c`; `tests/cases/FIND-02.py::verify_every_engine_is_found`, `tests/cases/FIND-02.py::verify_containers`; `tests/live/FIND-02.py::main` (six simulated engines in Chromium on Spark detail) |
| FIND-02 | AC2 | `tests/cases/FIND-02.py::verify_allowed_addresses`, `tests/cases/FIND-02.py::verify_containers` (unrelated containers receive no connection), `tests/cases/FIND-02.py::Spark.verify_requests`; `tests/native/discovery/candidates.c`; `tests/blood/discovery/agent/requests_tests.blood` (a program that is not the starting engine) |
| FIND-02 | AC3 | `tests/blood/discovery/agent/requests_tests.blood`, `tests/native/discovery/listeners.c` (sockets that change hands); `tests/cases/FIND-02.py::verify_limited_engines`, `tests/cases/FIND-02.py::verify_allowed_addresses`, `tests/cases/FIND-02.py::Spark.verify_requests` (every logged request is a permitted `GET`) |
| FIND-02 | AC4 | `tests/native/discovery/listeners.c`; `tests/cases/FIND-02.py::verify_every_engine_is_found`, `tests/cases/FIND-02.py::verify_runners`, `tests/cases/FIND-02.py::verify_containers`; `tests/live/FIND-02.py::main` (one engine stops and returns, five stay, the earlier second remains selectable) |
| FIND-02 | AC5 | `tests/blood/discovery/agent/requests_tests.blood`; `tests/cases/FIND-02.py::verify_limited_engines`; `tests/live/FIND-02.py::main` (the missing SGLang option is named) |
