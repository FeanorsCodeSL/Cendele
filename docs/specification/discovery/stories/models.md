# Discover locally served vLLM models without host administration
[Discovery](../README.md) · [User stories](../../stories.md)

Product contract for automatic local model discovery, inventory refresh, safe display naming, service-loss isolation, and coordination-peer detection on registered Sparks.

## User Stories

### Discover local vLLM services and model changes

#### FIND-01 — Find running models

**Story.** As the administrator, I want Cendelë to discover the models on registered Sparks and notice when they change, so that I can follow the active workload without maintaining a list.

- **AC1:** Given a registered Spark running a local model service on an allowed local address, when the service starts and later adds an alias for the same model, then the model appears automatically without entering its name, the alias appears alongside it under the same service run, and routine inventory refreshes do not trigger an extra metrics read.
- **AC2:** Given a discovered local model service on a registered Spark, when the running model is replaced with a different model, then the dashboard replaces the old visible names with the new model promptly under a new service run without leaving stale names visible.
- **AC3:** Given a local model service whose model list is denied, redirected, malformed, oversized, or contains sensitive paths or secrets, when the agent inspects the service, then unverified or sensitive text is never shown or logged, a safe model name from permitted service readings stays visible when available, and an available service with no safe name displays "Model name unavailable".
- **AC4:** Given a registered Spark reporting hardware readings alongside one or more local model services, when a service rejects access, redirects, returns malformed or oversized data, times out, or stops responding, then its stale names and metrics clear immediately, "Waiting for metrics" appears before three seconds and "Service unavailable" appears from three seconds onward, while the Spark's hardware readings and any other local service continue uninterrupted.
- **AC5:** Given a Spark with allowed local service addresses and a coordination port, when the agent checks for local models, then it contacts only those allowed local service addresses without following redirects or sending credentials, deduplicates shared wildcard listeners (including dual-stack IPv6 listeners) without suppressing independent listeners on the same port, ignores unsupported, malformed, or conflicting duplicate service measurements, and keeps valid throughput even when latency buckets are unusable.
- **AC6:** Given a registered Spark with an active coordination connection and a local worker process, when the worker stays active and later exits or the connection closes, then the agent reports the connection and worker status only while live without repeatedly scanning unrelated processes, and removes the worker and connection signals once withdrawn.
- **AC7:** Given a service reachable at several local addresses, when its preferred address changes during an outage, then the dashboard keeps a single warning for the service without restarting the wait. When a separate service takes over an address, its throughput excludes the previous service’s counters.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| FIND-01 | AC1 | `tests/cases/FIND-01.py::main`; `tests/live/FIND-01.py::main` (disposable loopback fixture in Chromium: initial model and alias alongside fresh hardware); `tests/blood/discovery/agent/inventory_tests.blood` (`"aliases keep a generation, model change, reset, restart and gaps rotate it"`); `tests/blood/discovery/agent/metrics_tests.blood` (`"vLLM engines and classic histogram retain typed zero, fractions and open bucket"`) |
| FIND-01 | AC2 | `tests/cases/FIND-01.py::main`; `tests/live/FIND-01.py::main` (disposable loopback fixture in Chromium: model replacement clears prior names); `tests/blood/discovery/agent/inventory_tests.blood` (`"aliases keep a generation, model change, reset, restart and gaps rotate it"`) |
| FIND-01 | AC3 | `tests/cases/FIND-01.py::main`; `tests/live/FIND-01.py::main` (disposable loopback fixture in Chromium: private inventory entries never appear); `tests/blood/discovery/agent/inventory_tests.blood` (`"inventory is bounded, deduplicated and subordinate to permitted metric labels"`); `tests/blood/discovery/hub/service_tests.blood` (`"missing metrics suppress names immediately and warn only from three seconds"`) |
| FIND-01 | AC4 | `tests/cases/FIND-01.py::main`; `tests/live/FIND-01.py::main` (disposable loopback fixture in Chromium: Spark detail shows `Service unavailable` at `missing_seconds >= 3` while hardware readings continue); `tests/blood/discovery/hub/service_tests.blood` (`"missing metrics suppress names immediately and warn only from three seconds"`) |
| FIND-01 | AC5 | `tests/native/discovery/listeners.c`, `tests/cases/FIND-01.py::main`, `tests/cases/FIND-01.py::verify_dual_stack_dedup`; `tests/blood/discovery/agent/metrics_tests.blood` (`"malformed and unsupported series cannot introduce a service"`, `"a bad histogram does not erase throughput"`, `"conflicting first-token counts clear the conflicted engine and keep partial coverage visible"`) |
| FIND-01 | AC6 | `tests/cases/FIND-01.py::main`, `tests/cases/FIND-01.py::verify_dual_stack_dedup` |
| FIND-01 | AC7 | `tests/native/discovery/listeners.c`, `tests/cases/FIND-01.py::verify_reuseport_and_interface_switch`, `tests/cases/FIND-01.py::verify_listener_transitions_and_backoff` |
