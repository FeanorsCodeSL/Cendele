# Findings fragment · Discovery

Verified code defects and test-coverage gaps found while auditing `discovery` (`T06`). None are modified by documentation tickets; consolidate into `plans/documentation-findings/investigation.md` for `/triage`.

## Code defects

### Conflicting `vllm:time_to_first_token_seconds_count` series survive instead of dropping the engine

- **Location:** `src/discovery/metrics.blood:106-109,161-166`
- **Effect:** When two metric lines for the same engine scope report differing `vllm:time_to_first_token_seconds_count` values, `record_series()` sets `series.bad_buckets = true` and overwrites `series.value.first_count` instead of setting `series.conflict = true`. During finalization (`metrics.blood:161-166`), `item.bad_buckets` clears `engine.buckets` while leaving the engine and the overwritten `first_count` in `ServiceMetrics.engines`, unlike conflicting `vllm:generation_tokens_total`, `vllm:num_requests_waiting`, or `vllm:kv_cache_usage_perc` lines which drop the engine.
- **Evidence:** `src/discovery/metrics.blood:106-109` (`if series.value.first_count is .Some(old) && old != count { series.bad_buckets = true }`) compared with `src/discovery/metrics.blood:88,99,103` (`series.conflict = true`) and `src/discovery/metrics.blood:161-166`.

### Dual-stack IPv6 wildcard listeners do not deduplicate `AF_INET` bindings on the same port

- **Location:** `src/discovery/native/peers.c:104-113,130-135`
- **Effect:** `observe_socket()` passes a `TCP_LISTEN` socket's `family` to `shared_listener(bindings, count, family, a)` when `idiag_src` is all zeros (`0.0.0.0` or `::`). Because `shared_listener()` checks `b->family == family && b->port == port && b->local`, a Linux dual-stack `[::]:port` wildcard listener (`IPV6_V6ONLY = 0`) accepting IPv4 traffic does not mark configured `AF_INET` bindings on that port as `duplicate = true`, allowing duplicate scrapes of the same vLLM server.
- **Evidence:** `src/discovery/native/peers.c:108` (`if (b->family == family && b->port == port && b->local)`) and `src/discovery/native/peers.c:130-135`.

## Test-coverage gaps

### No separate-machine HTTP probe isolation test

- **Location:** `tests/cases/FIND-01.py:82-84`, `tests/support/discovery.py:66-76,208-212`
- **Effect:** Automated acceptance tests verify binding allowlist enforcement, redirect refusal, and credential omission only against loopback fixtures (`127.0.0.1:8000`, `127.0.0.1:8100`, `127.0.0.1:8101`, `127.0.0.2:8101`, `127.0.0.1:8102`). No automated test runs a reachable HTTP endpoint on a separate machine or remote peer IP (such as the peer container in `worker_connection`) to prove the agent never initiates HTTP requests to another host.
- **Evidence:** `tests/support/discovery.py:208-212` binds HTTP test servers only on `127.0.0.1` and `127.0.0.2`; `tests/cases/FIND-01.py:82-84` checks logged requests on those loopback ports.

### No automated physical vLLM live validation

- **Location:** `tests/live/FIND-01.py:61-62`
- **Effect:** `tests/live/FIND-01.py` verifies browser discovery, model replacement, and `Service unavailable` against a disposable loopback Python fixture rather than an authorized running vLLM process on a DGX Spark.
- **Evidence:** `tests/live/FIND-01.py:61-62` records `pending="Confirm against an authorized running vLLM model on a physical Spark"`.

### Untested discovery boundary branches

- **Location:** `src/discovery/local.blood:24,110-112,133-143`, `src/discovery/native/peers.c:104-113`
- **Effect:** No automated unit or acceptance test asserts that `config.bindings.len() > 7` discards all configured bindings, that unseen bindings back off `1 -> 2 -> 4` ticks, that `Observation.services` exceeding `40,960` bytes clears `engine.buckets` before skipping a service, or that `shared_listener()` deduplicates bindings behind a wildcard `TCP_LISTEN` socket.
- **Evidence:** `tests/blood/discovery/agent/inventory_tests.blood`, `tests/blood/discovery/agent/metrics_tests.blood`, `tests/blood/discovery/hub/service_tests.blood`, and `tests/cases/FIND-01.py` contain no cases for these four branches.
