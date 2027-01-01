# Coordination peer and worker checks
[Discovery](README.md) · [System specification](../README.md)

Read this for how the Spark agent enumerates active local interface addresses, inspects Linux netlink TCP sockets for coordination peers, listener identity and shared wildcard listeners, finds inference engine processes and their addresses through `/proc`, and labels coordination peers with the engine of the local worker. Allowed addresses, identity and HTTP requests live in [Local models and metrics](models.md); wire structs (`PeerEvidence`, `Observation.addresses`) are owned by [Shared wire, hook, and browser contracts](../registration/contracts.md).

## Inspection flow

Socket and process diagnostics run inside `inspect_links(bindings, count, deadline, tick)` (`src/discovery/native/peers.c`, declared in `src/discovery/native/discovery.h`), called on every tick by the collector thread (`src/discovery/native/discovery.c`). Both netlink sockets stay open between ticks; a failed exchange reopens the diagnostics socket.

1. The deadline is `until = min(discovery_now() + 40 ms, deadline)`, where `agent_discover()` caps `deadline` at `240 ms` ([Local models and metrics](models.md#collection-flow-backoff-and-payload-cap)).
2. `refresh_addresses()` walks `getifaddrs()` on the first tick, when a `NETLINK_ROUTE` socket subscribed to link, IPv4 and IPv6 address changes has a message, every `60` ticks otherwise, and on every tick when that socket cannot be opened. It keeps up to `128` addresses of interfaces with `IFF_UP`, without IPv6 link-local ones, to decide which services are local, and up to `32` unique non-loopback addresses in `addresses[]` for the report.
3. `match_addresses()` sets `listener_evidence.local[i]` when the address of a service is an interface address, or a container address on a local bridge (`on_link`), and its port is neither the configured coordination port nor one that a serving process on this Spark names. A port that only a headless worker names belongs to another Spark, so a local service on it stays eligible.
4. `identify_listeners()` asks the kernel which socket answers at each local service address, one exact lookup per service. `listener_evidence.sockets[i]` holds a value derived from the socket cookie for [identity](models.md#identity). A zero means the identity is unknown. A direct bridge address has no lookup. [Service presence](#service-presence) uses the result of the lookup separately.
5. `check_listeners()` dumps `TCP_LISTEN` for `AF_INET` and `AF_INET6` separately. `INET_DIAG_REQ_BYTECODE` filters to the ports in question before the row limit applies. It runs on every tick when two services share a port, because only then can they share a listener, and includes the ports of the services. Otherwise it runs every `4` ticks without peers and looks for a listener on a coordination port.
6. `check_peers()` looks for coordination connections:
   - Known ones on every tick, with one exact `SOCK_DIAG_BY_FAMILY` lookup per entry of `links[]`, using its cached family and `struct inet_diag_sockid` (tuple, interface and 64-bit cookie).
   - New ones with a `TCP_ESTABLISHED` dump of both families, filtered to the coordination ports on either end. The kernel walks its whole connection table for it, so the [cadence](#limits) depends on how likely a group is.
7. `sockets()` reads replies into a `32,768`-byte buffer until `until`. A timeout, receive error, truncated frame, mismatched `nlmsg_seq`, `NLM_F_DUMP_INTR`, non-zero `NLMSG_DONE` status, trailing bytes, more than `8,192` rows or a lookup that returns another socket makes the result incomplete.
8. `observe_socket()` handles each row:
   - `TCP_LISTEN` records a listener on a coordination port, wildcard flags and address-specific bindings for [listener selection](#listener-selection).
   - `TCP_ESTABLISHED` requires a coordination port on either end, a local address in `addresses[]`, and a remote address that is neither in `addresses[]` nor loopback. IPv4-mapped addresses become IPv4. Accepted rows fill `links[]`, `peers[]` and `peer_ports[]`, preferring the local port.
9. An incomplete result withdraws every peer at once and schedules a search on the next tick.
10. `inspect_workers()` runs last, with the time left before `until`. When a scan is due it calls [`scan_processes()`](#process-scan) and rebuilds the coordination ports. A changed set of ports, or a process that makes a group more likely than before, schedules a search for peers on the next tick. With peers present, `present_workers()` re-reads `/proc/<pid>/comm` of known workers only, one live process per engine kind, and `port_workers()` labels each peer.
11. `agent_peer_data()` writes one line per address and one line per peer into an `8,192`-byte buffer read by `collect_peers()` (`src/discovery/local.blood`) into `Observation.addresses` and `Observation.peers`. A peer line is `"<local_ip> <local_port> <remote_ip> <remote_port> <0|1>"`, followed by the engine kind of the worker. A connection that several kinds could own gets one line per kind while the report stays within 32 peers. `collect_peers()` accepts five or six fields and sets `PeerEvidence.kind` from the sixth.

## Process scan

`scan_processes(until)` (`src/discovery/native/processes.c`) performs the I/O. `src/discovery/native/candidates.c` holds the parsing and selection rules and performs no I/O.

1. The walk visits numeric `/proc` entries in PID order. A process is identified by its PID and the inode number of its `/proc/<pid>` directory, so a reused PID counts as a new process. All reads of one process go through one `O_PATH` directory handle.
2. `comm` is read during the first four scans that see a process. After that it is read only when the last name was an engine, a worker, `docker-proxy`, an interpreter (`python*`, `pt_main_thread`) or a shell, because such a process can still become an engine through `exec` or a new title.
3. `cmdline` is read on every scan for engine names and `docker-proxy`, and for an interpreter during its first four scans, after its name changes, or while its command names an engine. The buffer is cleared after parsing. A command above 16 KiB is ignored, because an option that forbids a request could lie beyond the limit.
4. The address of an engine is worked out when it first appears and then kept for up to `15` scans while the process lives and its command keeps the same engine, options and coordination port. `locate_again()` ends that early when the listening socket at the address changes. An engine without a usable listener is tried on each of its first `75` scans and then on every fourth.
5. A deadline that ends the walk keeps the entries of the processes not visited. A deadline that ends address selection keeps the last candidate of each engine still present. The scan attempt advances the candidate list independently of its completeness. A failed directory walk, failed process or socket-table read, truncation, unresolved container address, deferred location, unresolved candidate conflicts or an expired deadline prevents that scan from confirming container absence. Workers of one engine sharing a listener count as one candidate. An explicit port takes precedence over default ports. Only different engine kinds still tied for the same endpoint make this part of the scan inconclusive.

### Start commands

`parse_start_command()` accepts a program or a Python script or module that starts a server:

| Kind | Program and subcommand | Python module | Default port |
|---|---|---|---|
| `vllm` | `vllm serve` | `vllm.entrypoints.openai.api_server`, `vllm.entrypoints.cli.main serve` | 8000 |
| `sglang` | `sglang serve` | `sglang.launch_server`, `sglang.cli.main serve` | 30000 |
| `tensorfold` | `tensorfold serve`, `tensorfold-native serve`, `tensorfold-dsv41 serve` | | 8080 |
| `llamacpp` | `llama-server`, `llama serve`, `llama server` | | 9931, then 8080 |
| `ollama` | `ollama serve`, `ollama start` | | 11434 |
| `trtllm` | `trtllm-serve` without a tool subcommand | `tensorrt_llm.commands.serve` | 8000 |

- A shell, editor, container client or wrapper whose arguments mention an engine is not an engine. The engine it starts is a process of its own.
- Options are read as `--name value` or `--name=value`, with `_` equal to `-`; the last one wins. `-p` is not a port: it is the prompt in `llama-server`, and no supported engine defines it as the port.
- `struct start_command` holds the kind, the port, the host as a binary address or scope, the coordination port, the metrics port and three flags (`--enable-metrics`, `--no-slots`, `--sleep-idle-seconds`). No text of the command is copied into it.
- The coordination port comes from `--master-port` (`vllm`, `tensorfold`) or `--dist-init-addr`, `--nccl-init-addr` and `--nccl-init` (`sglang`). With `--master-addr` or `--master` alone it is the engine's default: 29501 for `vllm`, 29551 for `tensorfold`.
- A process that serves no HTTP API of its own is not offered: `--headless`, `--uds`, `--unix-socket`, a `.sock` host, or `--node-rank` (`sglang`) or `--rank` (`tensorfold`) above zero. Its coordination port still counts.

### Address of an engine

`/proc/<pid>/net/tcp` and `tcp6` describe a network namespace, not a process. `select_listener()` therefore accepts only a listener whose UID equals the effective UID of the process and whose address agrees with `--host`:

1. The port of the start command. When it is not listening, or is not a usable number, no other port replaces it.
2. Without a port in the command, the default ports of the engine.
3. In another network namespace than the agent's, and when the command gives no usable port, the only listening port. Docker's resolver (`127.0.0.11`), the coordination and metrics ports of the engine and the ports of an Ollama process's own runners do not count.

The agent's namespace is recognised by comparing the inode number of `net/tcp`. The address to contact is then:

| Namespace | Address |
|---|---|
| The agent's | The listening address; `127.0.0.1` for an IPv4 wildcard, `::1` for `::` |
| Another, with a TCP `docker-proxy` command that maps to a container address from `net/fib_trie` and to the port | The published address and port, when it is a wildcard, loopback or local interface address |
| Another, otherwise | The container's IPv4 address, when it is on-link on a local bridge (`/sys/class/net/<name>/bridge`) |

A container listener on loopback is unreachable and is not offered. The metrics port is checked and translated the same way, and is `0` when it cannot be reached at the chosen address.

`settle_candidates()` keeps one engine per address: a port given in a command wins over a default port, repeated processes of one engine count once, and two different kinds with equal claims are both dropped.

`engine_candidates(out, capacity)` copies the result of the last scan. Call it on the thread that runs `inspect_links()`, or after that thread has finished. `parent` is the PID of the `ollama` or `llama-server` process that started a `llama-server`, and `0` otherwise. `inode` and `started` tell a process from a later one with the same PID. PIDs stay inside the agent.

## Coordination ports and worker kinds

The agent watches up to four ports: the configured one (default `29501`, set through `agent_coordination()` for `1..=65535`), then the distinct ports of start commands in PID order.

| Kind | Worker process |
|---|---|
| `vllm` | `comm` starting with `vllm::worker` or `vllm-worker`, ignoring case |
| `sglang` | `comm` starting with `sglang::sched`, ignoring case |
| `tensorfold` | A recognised `tensorfold` process |

`port_workers()` decides which kinds have a live worker for a peer's port. A port named by a start command counts only workers of that kind. Any other port counts the kinds that no start command claims, then a TensorFold process without a coordination port, then every present kind. `worker` is true when at least one kind remains, and every remaining kind is sent as a peer of its own.

## Listener selection

`inspect_links()` returns `struct listener_evidence` for the services in registration order. Each `local[i]` records an active interface address on a port other than the coordination ports. For each binding on a matching port, `observe_socket()` records wildcard flags from the listener dump. IPv4 `0.0.0.0` sets `WILDCARD_IPV4`. IPv6 `[::]` sets `WILDCARD_DUAL` when `INET_DIAG_SKV6ONLY` is present and zero, or `WILDCARD_IPV6` otherwise. IPv4-mapped specific addresses in the IPv6 dump match IPv4 bindings.

`select_listeners()` in `src/discovery/native/listeners.c` consumes this evidence, the immutable bindings, the tick and the prior `listener_state`. It updates the bounded state in place and returns a `listener_plan` before any HTTP request.

- When no listener dump starts (every service has a port of its own, or the diagnostics socket cannot be opened), each local binding is eligible with unknown listener kind. The cache stays intact.
- When a dump starts, only complete per-family results update the cache. An incomplete family contributes its last complete result if one exists. Partial rows are discarded. Any failed inspection still withdraws coordination peers and schedules a full retry on the next tick.
- A specific listener stays independent. For each wildcard scope on a port, the first local binding without a specific listener represents that scope. Unknown bindings remain independent.

| Bindings | Evidence needed to share one listener |
|---|---|
| IPv4 and IPv6 | Both families known and the dual-stack wildcard alone. Separate IPv4 and IPv6 wildcards stay independent. |
| IPv4 only | Known IPv4 wildcard, or both families known with a dual-stack wildcard. |
| IPv6 only | Known IPv6 wildcard of either kind. |

The order of cache changes matters when a specific listener moves between two bindings in one tick.

1. Attaching a new process wakes the binding immediately, including during the retry delay after retirement. Wake newly local bindings. Clear a selected wildcard binding's former specific history before accepting a handoff.
2. When a local specific listener displaces a wildcard, hand the wildcard history to its eligible fallback before clearing the displaced binding.
3. Clear duplicate wildcard caches, including departed addresses. A departed binding with a known specific service keeps its independent history. An active duplicate with an observed wildcard or unknown listener wakes the representative and transfers history only if the representative has no observed service. A duplicate with a cached specific listener wakes an unseen representative once without transferring history. An unobserved or retired duplicate leaves the representative's backoff intact.
4. Clearing an observed cache marks that endpoint for [generation rotation](models.md#model-naming-and-generation-rotation). Only selected bindings whose retry tick has arrived receive a metrics request. [Collection](models.md#collection-flow-backoff-and-payload-cap) applies response-dependent updates.

`set_retirement()` records `retired`, `fresh_generation` and pending rotation on the endpoint outside the transferable cache. Duplicate suppression and wildcard changes preserve them. An active source wakes a retired target without copying history. When an active target with `fresh_generation` accepts a handoff, it must rotate again. Only an available reading clears pending rotation. A reassigned slot clears both flags and starts with rotation pending.

## Service presence

`confirm_services()` in `src/discovery/native/listeners.c` evaluates each binding after listener selection and duplicate suppression. `agent_service_source()` returns mutually exclusive `present` and `absent` flags, both false for unknown, plus `absence_cached`, `retired` and `fresh_generation`. The [collection loop](models.md#collection-flow-backoff-and-payload-cap) combines this evidence with HTTP results.

- Unselected bindings give unknown, including wildcard aliases with a socket, duplicate publications, unavailable interfaces and coordination ports. A departed direct bridge with no selectable host address can still confirm absence.
- A selected binding with a live owner gives presence. `service_origin.owner` retains the last attached process across scans. `process_state()` checks the PID and start time in `/proc/<pid>/stat`. A missing process directory, a different start time or a zombie or dead state confirms departure. Failed or unreadable process data leaves ownership unknown.
- A local `TCP_LISTEN` response gives presence even without a cookie. Only a complete kernel reply with the matching sequence, exact echoed request and `-ENOENT` confirms an empty port. Missing, truncated, interrupted, late or other error replies give unknown. An empty port confirms local absence only without a prior owner or after confirmed owner exit.
- For a published container, a listener matching the original proxy cookie can outlive the engine. A different socket gives presence. A listener whose identity cannot be compared leaves the result unknown.
- Both published and direct containers require confirmed owner exit and a complete [process scan](#process-scan) with no replacement at that endpoint. The current inventory includes newly found primary and alternate publications before attachment on the next tick. A direct bridge matches the exact address and port. Between complete scans, `absence_cached` can carry the last confirmed absence for the remaining three ticks of the four-tick cadence. A missed scan, incomplete scan or conflicting evidence invalidates that confirmation.

## Limits

- Execution deadline: `40 ms` (`40,000,000` ns) shared across netlink and `/proc` checks, capped by the `240 ms` deadline of the collector thread.
- Coordination ports: `4`, the configured one (`/etc/cendele/agent.json`, `1..=65535`, default `29501`) and those of start commands.
- Search for new coordination peers: on the first tick, on the tick after an incomplete result, and when a listener on a coordination port appears. Then every `15` ticks with peers. Without peers, every `4` ticks when a coordination port has a listener, a start command names one or a vLLM worker runs; every `15` ticks when only processes that might be workers run; every `60` ticks otherwise.
- Listener dump: every tick when two services share a port, otherwise every `4` ticks without peers.
- Socket and address caps: `128` local addresses, `32` unique non-loopback addresses in a report (`addresses[32]`), `32` established coordination peers (`peers[32]`, `links[32]`), `8,192` netlink rows per `sockets()` call, `32,768`-byte netlink receive buffer, `8,192`-byte `agent_peer_data()` output buffer.
- Process scan bounds: one scan every `4` ticks, `4,096` processes, `16 KiB` per command line, `64` engines, `64` published ports, `32` workers, `64` listeners per engine, all within `until`.
- Privacy boundary: command lines, process names, process IDs, interface indices and kernel socket cookies are never logged or sent to the Hub. Of a command only the fields of `struct start_command` survive parsing.

## Decisions

- [Remove a service from live views after 30 seconds of confirmed absence](../../adr/0017-confirm-service-departure.md)
- [Find engines from their processes and identify them before reading](../../adr/0013-engine-discovery.md)
