# Coordination peer and worker checks
[Discovery](README.md) · [System specification](../README.md)

Read this for how the Spark agent enumerates active local interface addresses, inspects Linux netlink TCP sockets for coordination peers and shared wildcard listeners, finds inference engine processes and their addresses through `/proc`, and labels coordination peers with the engine of the local worker. Local binding configuration and HTTP scraping live in [Local models and metrics](models.md); wire structs (`PeerEvidence`, `Observation.addresses`) are owned by [Shared wire, hook, and browser contracts](../registration/contracts.md).

## Inspection flow

Socket and process diagnostics run inside `inspect_links(bindings, count, deadline, tick)` (`src/discovery/native/peers.c`, declared in `src/discovery/native/discovery.h`), called at the start of the background `read_metrics` thread (`src/discovery/native/discovery.c`) before `/metrics` scraping.

1. `inspect_links()` sets its deadline to `until = min(discovery_now() + 40 ms, deadline)`, where `deadline` is capped at `240 ms` by `agent_discover()` ([Local models and metrics](models.md)).
2. `interface_addresses(bindings, count, scan.evidence.local)` resets `address_count = 0` and starts with an empty `listener_evidence.local` array, then walks `getifaddrs()` over interfaces with `IFF_UP` and `AF_INET` or `AF_INET6` addresses. For each canonical IP address, it marks `local[i] = true` whenever `bindings[i].port` is not one of the [coordination ports](#coordination-ports-and-worker-kinds) and `bindings[i].ip` matches; loopback addresses can satisfy `local` for HTTP bindings. Unique non-loopback (`!(ifa_flags & IFF_LOOPBACK)`) addresses are appended to `addresses[]` up to `32` entries.
3. `inspect_sockets()` computes `refresh = tick >= next_inventory` (`next_inventory` starts at `0`, so the first tick performs a full dump). When `!refresh && peer_count == 0 && count <= 1`, `inspect_sockets()` returns without opening a netlink socket.
4. Otherwise `inspect_sockets()` records `previous = peer_count`, resets `peer_count = 0`, opens a `NETLINK_SOCK_DIAG` raw socket (`SOCK_CLOEXEC`), and invokes `check_links()`:
   - When `count > 1`, requests separate `AF_INET` and `AF_INET6` dumps for `1U << TCP_LISTEN`. `INET_DIAG_REQ_BYTECODE` filters to the configured ports before the row limit applies. A failed dump reopens the netlink socket. The scan records completion separately for each family and returns both results for [listener selection](#listener-selection).
   - When `refresh` is true, sends separate `AF_INET` and `AF_INET6` `SOCK_DIAG_BY_FAMILY` dumps for `1U << TCP_ESTABLISHED` filtered via `INET_DIAG_REQ_BYTECODE` (`INET_DIAG_BC_S_EQ` or `INET_DIAG_BC_D_EQ`) to the coordination ports, reopening the socket if `AF_INET` fails.
   - When `!refresh`, sends one targeted `SOCK_DIAG_BY_FAMILY` lookup (`NLM_F_REQUEST`, `1U << TCP_ESTABLISHED`) for each prior `links[i]` entry using its cached `family` and exact `struct inet_diag_sockid` (socket tuple, `idiag_if`, and 64-bit `idiag_cookie`).
5. `sockets()` polls and reads non-blocking `recv(..., MSG_TRUNC)` replies into a `32,768`-byte buffer until `until`. Any timeout, poll/receive error, truncated frame (`bytes > 32768`), mismatched `nlmsg_seq`, `NLM_F_DUMP_INTR`, non-zero `NLMSG_DONE` status, malformed or trailing bytes, row count exceeding `8,192`, or targeted lookup mismatch returns `false`.
6. For each `struct inet_diag_msg` row, `observe_socket()` inspects `AF_INET` and `AF_INET6` entries:
   - `TCP_LISTEN` records wildcard flags and address-specific bindings for [listener selection](#listener-selection).
   - `TCP_ESTABLISHED`: accepts sockets whose local or remote port is a coordination port (up to `32` entries), unwraps IPv4-mapped IPv6 addresses to IPv4 via `ip_address()`, and requires `local` IP to match `addresses[]`, `remote` IP not to match `addresses[]`, and `remote` IP not to be loopback (`127.*` or `::1`). Accepted sockets store `{family, row->id}` in `links[]` and `"<local_ip> <local_port> <remote_ip> <remote_port>"` in `peers[]`, and the matched coordination port in `peer_ports[]`, preferring the local port.
7. After closing the netlink socket, if `check_links()` returned `false`, `inspect_sockets()` clears `peer_count = 0` immediately and sets `next_inventory = tick + 1` to schedule a full dump on the next tick. On a complete `refresh`, it sets `next_inventory = tick + 15` when `peer_count > 0` or `next_inventory = tick + 4` when `peer_count == 0`.
8. `inspect_workers()` runs last, with the time left before `until`. When `tick >= next_scan` it calls [`scan_processes()`](#process-scan), sets `next_scan = tick + 4`, and rebuilds the coordination ports; a changed set schedules a full netlink dump on the next tick. When `peer_count > 0` it calls `present_workers()`, which re-reads `/proc/<pid>/comm` of known workers only, one live process per engine kind, and stores the result of `port_workers()` for each peer.
9. `agent_peer_data()` writes one line per address and one line per peer into an `8,192`-byte buffer read by `collect_peers()` (`src/discovery/local.blood`) into `Observation.addresses` and `Observation.peers`. A peer line is `"<local_ip> <local_port> <remote_ip> <remote_port> <0|1>"`, followed by the engine kind when exactly one kind fits. `collect_peers()` accepts five or six fields and sets `PeerEvidence.kind` from the sixth.

## Process scan

`scan_processes(until)` (`src/discovery/native/processes.c`) performs the I/O. `src/discovery/native/candidates.c` holds the parsing and selection rules and performs no I/O.

1. The walk visits numeric `/proc` entries in PID order. A process is identified by its PID and the inode number of its `/proc/<pid>` directory, so a reused PID counts as a new process. All reads of one process go through one `O_PATH` directory handle.
2. `comm` is read during the first four scans that see a process. After that it is read only when the last name was an engine, a worker, `docker-proxy`, an interpreter (`python*`, `pt_main_thread`) or a shell, because such a process can still become an engine through `exec` or a new title.
3. `cmdline` is read on every scan for engine names and `docker-proxy`, and for an interpreter during its first four scans, after its name changes, or while its command names an engine. The buffer is cleared after parsing. A command above 16 KiB is ignored, because an option that forbids a request could lie beyond the limit.
4. A deadline that ends the walk keeps the entries of the processes not visited. A deadline that ends address selection keeps the last candidate of each engine still present.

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

`engine_candidates(out, capacity)` copies the result of the last scan. Call it on the thread that runs `inspect_links()`, or after that thread has finished. `parent` is the PID of the `ollama` process that started a `llama-server`, and `0` otherwise. PIDs stay inside the agent.

## Coordination ports and worker kinds

The agent watches up to four ports: the configured one (default `29501`, set through `agent_coordination()` for `1..=65535`), then the distinct ports of start commands in PID order.

| Kind | Worker process |
|---|---|
| `vllm` | `comm` starting with `vllm::worker` or `vllm-worker`, ignoring case |
| `sglang` | `comm` starting with `sglang::sched`, ignoring case |
| `tensorfold` | A recognised `tensorfold` process |

`port_workers()` decides which kinds have a live worker for a peer's port. A port named by a start command counts only workers of that kind. Any other port counts the kinds that no start command claims, then a TensorFold process without a coordination port, then every present kind. `worker` is true when at least one kind remains; `kind` is sent when exactly one does.

## Listener selection

`inspect_links()` returns `struct listener_evidence` for the configured bindings in registration order. Each `local[i]` records an active interface address on a port other than the coordination ports. For each binding on a matching port, `observe_socket()` records wildcard flags from the listener dump. IPv4 `0.0.0.0` sets `WILDCARD_IPV4`. IPv6 `[::]` sets `WILDCARD_DUAL` when `INET_DIAG_SKV6ONLY` is present and zero, or `WILDCARD_IPV6` otherwise. IPv4-mapped specific addresses in the IPv6 dump match IPv4 bindings.

`select_listeners()` in `src/discovery/native/listeners.c` consumes this evidence, the immutable bindings, the tick and the prior `listener_state`. It updates the bounded state in place and returns a `listener_plan` before any HTTP request.

- When no listener dump starts (one binding or the initial netlink socket fails to open), each local binding is eligible with unknown listener kind. The cache stays intact.
- When a dump starts, only complete per-family results update the cache. An incomplete family contributes its last complete result if one exists. Partial rows are discarded. Any failed inspection still withdraws coordination peers and schedules a full retry on the next tick.
- A specific listener stays independent. For each wildcard scope on a port, the first local binding without a specific listener represents that scope. Unknown bindings remain independent.

| Bindings | Evidence needed to share one listener |
|---|---|
| IPv4 and IPv6 | Both families known and the dual-stack wildcard alone. Separate IPv4 and IPv6 wildcards stay independent. |
| IPv4 only | Known IPv4 wildcard, or both families known with a dual-stack wildcard. |
| IPv6 only | Known IPv6 wildcard of either kind. |

The order of cache changes matters when a specific listener moves between two bindings in one tick.

1. Wake newly local bindings. Clear a selected wildcard binding's former specific history before accepting a handoff.
2. When a local specific listener displaces a wildcard, hand the wildcard history to its eligible fallback before clearing the displaced binding.
3. Retire duplicate wildcard bindings, including departed addresses. A departed binding with a known specific service keeps its independent history. A duplicate with an observed wildcard or unknown listener wakes the representative and transfers history only if the representative has no observed service. A duplicate with a cached specific listener wakes an unseen representative once without transferring history. An unobserved duplicate leaves the representative's backoff intact.
4. Clearing an observed cache marks that endpoint for [generation rotation](models.md#model-naming-and-generation-rotation). Only selected bindings whose retry tick has arrived receive a metrics request. [Collection](models.md#collection-flow-backoff-and-payload-cap) applies response-dependent updates.

## Limits

- Execution deadline: `40 ms` (`40,000,000` ns) shared across netlink and `/proc` checks, capped by the `240 ms` background discovery thread deadline.
- Coordination ports: `4`, the configured one (`/etc/cendele/agent.json`, `1..=65535`, default `29501`) and those of start commands.
- Netlink refresh cadence: startup (`tick 1`), every `4` ticks with `peer_count == 0`, every `15` ticks with `peer_count > 0`, and `tick + 1` after any incomplete dump or failed targeted socket check.
- Wildcard `TCP_LISTEN` check: runs on every tick whenever `count > 1`.
- Socket and address caps: `32` unique non-loopback interface addresses (`addresses[32]`), `32` established coordination peers (`peers[32]`, `links[32]`), `8,192` netlink rows per `sockets()` call, `32,768`-byte netlink receive buffer, `8,192`-byte `agent_peer_data()` output buffer.
- Process scan bounds: one scan every `4` ticks, `4,096` processes, `16 KiB` per command line, `64` engines, `64` published ports, `32` workers, `64` listeners per engine, all within `until`.
- Privacy boundary: command lines, process names, process IDs, interface indices and kernel socket cookies are never logged or sent to the Hub. Of a command only the fields of `struct start_command` survive parsing.

## Decision

[Discover serving endpoints from bounded local evidence](../../adr/0005-bounded-local-discovery.md)
