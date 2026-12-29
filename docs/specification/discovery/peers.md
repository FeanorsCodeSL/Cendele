# Coordination peer and worker checks
[Discovery](README.md) · [System specification](../README.md)

Read this for how the Spark agent enumerates active local interface addresses, inspects Linux netlink TCP sockets for coordination peers and shared wildcard listeners, and detects local vLLM worker processes through `/proc/<pid>/comm`. Local binding configuration and HTTP scraping live in [Local models and metrics](models.md); wire structs (`PeerEvidence`, `Observation.addresses`) are owned by [Shared wire, hook, and browser contracts](../registration/contracts.md).

## Inspection flow

Socket and worker diagnostics run inside `inspect_links(bindings, count, deadline, tick)` (`src/discovery/native/peers.c`, declared in `src/discovery/native/discovery.h`), called at the start of the background `read_metrics` thread (`src/discovery/native/discovery.c`) before `/metrics` scraping.

1. `inspect_links()` sets its deadline to `until = min(discovery_now() + 40 ms, deadline)`, where `deadline` is capped at `240 ms` by `agent_discover()` ([Local models and metrics](models.md)).
2. `interface_addresses(bindings, count, scan.evidence.local)` resets `address_count = 0` and starts with an empty `listener_evidence.local` array, then walks `getifaddrs()` over interfaces with `IFF_UP` and `AF_INET` or `AF_INET6` addresses. For each canonical IP address, it marks `local[i] = true` whenever `bindings[i].port != coordination` (default `29501`, set via `agent_coordination()` for ports `1..=65535`) and `bindings[i].ip` matches; loopback addresses can satisfy `local` for HTTP bindings. Unique non-loopback (`!(ifa_flags & IFF_LOOPBACK)`) addresses are appended to `addresses[]` up to `32` entries.
3. `inspect_links()` computes `refresh = tick >= next_inventory` (`next_inventory` starts at `0`, so the first tick performs a full dump). When `!refresh && peer_count == 0 && count <= 1`, `inspect_links()` returns immediately without opening a netlink socket.
4. Otherwise `inspect_links()` records `previous = peer_count`, resets `peer_count = 0`, opens a `NETLINK_SOCK_DIAG` raw socket (`SOCK_CLOEXEC`), and invokes `check_links()`:
   - When `count > 1`, requests separate `AF_INET` and `AF_INET6` dumps for `1U << TCP_LISTEN`. `INET_DIAG_REQ_BYTECODE` filters to the configured ports before the row limit applies. A failed dump reopens the netlink socket. The scan records completion separately for each family and returns both results for [listener selection](#listener-selection).
   - When `refresh` is true, sends separate `AF_INET` and `AF_INET6` `SOCK_DIAG_BY_FAMILY` dumps for `1U << TCP_ESTABLISHED` filtered via `INET_DIAG_REQ_BYTECODE` (`INET_DIAG_BC_S_EQ` or `INET_DIAG_BC_D_EQ`) to `coordination`, reopening the socket if `AF_INET` fails.
   - When `!refresh`, sends one targeted `SOCK_DIAG_BY_FAMILY` lookup (`NLM_F_REQUEST`, `1U << TCP_ESTABLISHED`) for each prior `links[i]` entry using its cached `family` and exact `struct inet_diag_sockid` (socket tuple, `idiag_if`, and 64-bit `idiag_cookie`).
5. `sockets()` polls and reads non-blocking `recv(..., MSG_TRUNC)` replies into a `32,768`-byte buffer until `until`. Any timeout, poll/receive error, truncated frame (`bytes > 32768`), mismatched `nlmsg_seq`, `NLM_F_DUMP_INTR`, non-zero `NLMSG_DONE` status, malformed or trailing bytes, row count exceeding `8,192`, or targeted lookup mismatch returns `false`.
6. For each `struct inet_diag_msg` row, `observe_socket()` inspects `AF_INET` and `AF_INET6` entries:
   - `TCP_LISTEN` records wildcard flags and address-specific bindings for [listener selection](#listener-selection).
   - `TCP_ESTABLISHED`: accepts sockets where `local_port == coordination || remote_port == coordination` (up to `32` entries), unwraps IPv4-mapped IPv6 addresses to IPv4 via `ip_address()`, and requires `local` IP to match `addresses[]`, `remote` IP not to match `addresses[]`, and `remote` IP not to be loopback (`127.*` or `::1`). Accepted sockets store `{family, row->id}` in `links[]` and `"<local_ip> <local_port> <remote_ip> <remote_port>"` in `peers[]`.
7. After closing the netlink socket, if `check_links()` returned `false`, `inspect_links()` clears `peer_count = 0` immediately and sets `next_inventory = tick + 1` to schedule a full dump on the next tick. On a complete `refresh`, it sets `next_inventory = tick + 15` when `peer_count > 0` or `next_inventory = tick + 4` when `peer_count == 0`.
8. Worker detection executes only when `peer_count > 0` (`worker = peer_count && worker_present(until, tick)`):
   - `worker_present()` returns `false` if `discovery_now() >= until` or `tick < retry`.
   - When its single cached path `static char path[40]` is non-empty, `worker_name(path)` opens `path` (`O_RDONLY | O_CLOEXEC`), reads up to `16` bytes, and matches case-insensitive prefixes `"vllm::worker"` (12 bytes) or `"vllm-worker"` (11 bytes). A hit returns `true` without opening `/proc`.
   - On a cache miss, `worker_present()` scans `/proc` for numeric-PID entries (`isdigit(pid[0])`, `strlen(pid) <= 10`) up to `4,096` processes while `discovery_now() < until`, checking `/proc/<pid>/comm` and caching the first matching path in `path[40]`. If no worker matches, it clears `*path = 0` and sets `retry = tick + 4`.
9. `agent_peer_data()` (`src/discovery/native/peers.c`) writes one line per address and one line per peer (`"<local_ip> <local_port> <remote_ip> <remote_port> <0|1>"`) into an `8,192`-byte buffer read by `collect_peers()` (`src/discovery/local.blood`) into `Observation.addresses` and `Observation.peers`. Process IDs, `/proc/<pid>/comm` strings, interface indices, and kernel socket cookies stay inside `peers.c` and are never exported to the Hub.

## Listener selection

`inspect_links()` returns `struct listener_evidence` for the configured bindings in registration order. Each `local[i]` records an active interface address on a port other than the coordination port. For each binding on a matching port, `observe_socket()` records wildcard flags from the listener dump. IPv4 `0.0.0.0` sets `WILDCARD_IPV4`. IPv6 `[::]` sets `WILDCARD_DUAL` when `INET_DIAG_SKV6ONLY` is present and zero, or `WILDCARD_IPV6` otherwise. IPv4-mapped specific addresses in the IPv6 dump match IPv4 bindings.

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
- Coordination port: default `29501`, configurable via `/etc/cendele/agent.json` in `1..=65535`.
- Netlink refresh cadence: startup (`tick 1`), every `4` ticks with `peer_count == 0`, every `15` ticks with `peer_count > 0`, and `tick + 1` after any incomplete dump or failed targeted socket check.
- Wildcard `TCP_LISTEN` check: runs on every tick whenever `count > 1`.
- Socket and address caps: `32` unique non-loopback interface addresses (`addresses[32]`), `32` established coordination peers (`peers[32]`, `links[32]`), `8,192` netlink rows per `sockets()` call, `32,768`-byte netlink receive buffer, `8,192`-byte `agent_peer_data()` output buffer.
- Worker probe bounds: runs only when `peer_count > 0`; `1` cached `/proc/<pid>/comm` path (`path[40]`); `16`-byte read matching case-insensitive `vllm::worker` or `vllm-worker`; `4,096`-process `/proc` scan cap within `until`; `4`-tick retry backoff after a miss.
- Privacy boundary: process IDs, process names, interface indices, and kernel socket cookies are never sent to the Hub.

## Decision

[Discover serving endpoints from bounded local evidence](../../adr/0005-bounded-local-discovery.md)
