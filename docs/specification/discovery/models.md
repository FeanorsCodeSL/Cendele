# Local models and metrics
[Discovery](README.md) · [System specification](../README.md)

The [discovery decision](../../adr/0005-bounded-local-discovery.md) governs the [service and peer evidence](../registration/pairing.md#shared-contracts) a Spark supplies.

## Select local sources

1. Start with `127.0.0.1:8000`. At agent startup, read optional `/etc/cendele/agent.json`. A configuration such as `{"bindings":[{"ip":"127.0.0.1","port":8100}],"coordination_port":29501}` adds an endpoint on that host. Allow up to seven additional local IP and port pairs. Deduplicate equivalent local endpoints.
2. Use [local socket and process evidence](#check-participants) for the configured coordination port, default 29501. Send local interface addresses, tuples and a worker process signal only. Never fetch a remote endpoint from a peer observation. Missing or incomplete kernel evidence leaves peer membership unresolved.
3. Use bounded reads without redirects or inference credentials. Keep discovery work within the collection budget and preserve hardware reporting on failure.

The release agent uses [the HTTP-only transport](../../adr/0010-agent-http-dependencies.md). Requests use the explicit local address and port. The agent links the Ubuntu libcurl archive and loads the system OpenSSL runtime.

## Check participants

[Local diagnostics](../../../src/discovery/native/peers.c) refresh interface addresses on every tick. Enumerate established TCP sockets at startup, every four ticks without a match and every 15 ticks with a match. Check known connections on intervening ticks by address family, socket tuple, interface and kernel cookie. A failed or incomplete lookup withdraws the evidence immediately and schedules enumeration on the next tick. Check wildcard listeners each tick when multiple bindings can refer to the same server.

Recheck the last worker’s process name on every tick with established peers. If it disappears or changes, search up to 4,096 local process names within the shared 40 ms deadline. Retry after four ticks when no worker is visible. The agent never sends process IDs or kernel cookies to the Hub.

## Track a service

1. Read `/metrics` once per second per service. Refresh `/v1/models` every 15 seconds and on observed change. Keep safe model names only, with the canonical name first. A denied inventory can leave a safe name from permitted metrics.
2. Identify an endpoint by its address and port and a generation by its observable run. A restart, incompatible counter continuity or model replacement starts a new generation. An unobservable idle restart cannot be detected. Multiple aliases share one set of engine counters.
3. Preserve the engine scope, using `service` for an unlabelled source. Retain generation tokens, waiting requests, used cache fraction and cumulative time-to-first-token buckets and count. A null upper bound represents positive infinity. Suppress stale measurements and flag loss of a known service after three seconds.
