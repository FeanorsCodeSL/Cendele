# Automatic vLLM discovery on registered Sparks

Research verified 2026-12-27 for the [monitoring investigation](investigation.md). A native agent can identify a local serving endpoint. Mapping headless workers to it needs separate evidence.

## Key findings

1. **Find a service locally.** Try the vLLM default HTTP port `8000` on loopback or a short allowlist of locally configured bindings. Docker host networking shares the host stack. A bridge deployment may publish a different host port. Use short timeouts, capped responses and backoff. Disable redirects. Never probe remote peers or scan port ranges. [A, B]
2. **Identify served names.** Periodically GET `/v1/models` and extract only safe display names from `data[].id`. One base model may have aliases and LoRA adapters. The list alone cannot identify exact weights. Discard paths, URLs, `root`, raw bodies and unrecognized fields locally. [A, C]
3. **Reuse [service telemetry](spark-telemetry.md).** Require known `vllm:` series to identify vLLM. Their `model_name` label uses the first served name and can default to a path. Apply the same filtering. If the inventory requires authentication, keep only the partial name from an independently permitted `/metrics` response. Respect access denials and mark missing names unknown. No credential lookup. [A, C]

## Joining workers to the head

**Automatic inference to validate.** Multi-node vLLM multiprocessing uses the shared master address and port for TCP initialization. The documented example runs rank zero as head and other ranks headless. Linux exposes established connections in the local network namespace. A local vLLM worker name is weak corroboration because process names can change or truncate. [D, E]

On host networking, compare both agents' current observations of the same established connection to the expected master port (default `29501` or locally declared). Limit matching to registered peers. Require a unique local vLLM head, evidence of a worker and repeated agreement. Advertise only matched peer references and freshness to the Hub. Label this group **inferred**. Never connect to the coordination port. A connection alone cannot prove membership or rank.

**Stronger optional evidence.** A cooperating launcher could publish a short-lived, read-only local record from known non-secret settings. Include a shared per-launch ID, local service reference, backend, `nnodes`, `node-rank`, headless flag and expiry. The agent advertises validated fields over its existing Hub connection. Require one head and distinct current ranks. Keep missing ranks visible. Avoid the Docker socket, raw command lines, environment, logs and `/server_info`. Launch arguments may include API keys. [A, B, C, D]

## Open questions and unknowns

No live probes ran. Verify whether coordination connections persist and worker names remain visible without privileges on supported versions. Bridge isolation, Ray, proxies, conflicting ranks, restarts or two services using the same model can leave membership unresolved. Expire stale matches. Show each machine and service separately until evidence agrees. Check that a model switch replaces old associations and one service contributes throughput only once.

## Sources

All sources verified 2026-12-27.

- A. vLLM [server flags, ports and names](https://docs.vllm.ai/en/stable/cli/serve/).
- B. Docker [host mode](https://docs.docker.com/engine/network/drivers/host/), [published ports](https://docs.docker.com/engine/network/port-publishing/) and [daemon privileges](https://docs.docker.com/engine/security/).
- C. vLLM [model listing](https://docs.vllm.ai/en/stable/serving/online_serving/), [model card construction](https://github.com/vllm-project/vllm/blob/main/vllm/entrypoints/openai/models/serving.py#L59-L154) and [authentication boundaries](https://docs.vllm.ai/en/stable/usage/security/).
- D. vLLM [multi-node launch](https://docs.vllm.ai/en/stable/serving/parallelism_scaling/), [master selection](https://github.com/vllm-project/vllm/blob/main/vllm/distributed/parallel_state.py#L1818-L1821), [TCP initialization](https://github.com/vllm-project/vllm/blob/main/vllm/utils/network_utils.py#L113-L125) and [worker titles](https://github.com/vllm-project/vllm/blob/main/vllm/v1/executor/multiproc_executor.py#L1199-L1226).
- E. Linux [socket diagnostics](https://man7.org/linux/man-pages/man7/sock_diag.7.html), [network namespaces](https://man7.org/linux/man-pages/man7/network_namespaces.7.html) and [process names](https://man7.org/linux/man-pages/man5/proc_pid_comm.5.html).
