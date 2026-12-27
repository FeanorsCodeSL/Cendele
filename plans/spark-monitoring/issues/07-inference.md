# T7 — Show throughput, queue, cache and meaningful first-token latency

Status: Integrated

Branch: t7-inference

Worktree: .worktrees/t7-inference

Session: spark-monitoring

Show each service’s derived measurements and trends. Compute current rates, queue, cache and the one-minute latency estimate from the T5 observations. Preserve engine scope. Count each generation series once and omit conflicting contributions. Show sample count and an explicit insufficient-data state.

- Mapped User Stories — RATE-01
- Blocked by: T3, T5
- Own `src/inference/package.blood`, `src/inference/series.blood`, `src/inference/histogram.blood`, `src/inference/panel.blood`, `tests/cases/RATE-01.py` and `tests/live/RATE-01.py`.
- Contract — Register a service `Projector` and `Panel`. The aggregation input is a set of eligible service identities from the snapshot contract. When no membership provider runs, display per-service values only. Test multi-service aggregation through the public projection with explicit eligible sets. Exercise real membership-driven totals in T8. No second scraper.

## Verification

- RATE-01 Gate 1 — `python scripts/check.py RATE-01`. Two names on a single 42-token/s source yield 42. A distinct 26-token/s source adds 26 only when included. Compare 19 and 20 first tokens in one minute. Test empty traffic, invalid counters, missing buckets and resets. Show unavailable values instead of spikes. Vary arrival time and engine scope. Check queue counts, cache percentages, an open-ended percentile and recovery after 60 valid seconds following a gap.
- RATE-01 Gate 2 — `python scripts/live.py RATE-01`. Send a known stream through the test service, including a slowdown. Compare the screen with its counters and first-token distribution. Capture 19 versus 20 observations and the reset gap. Cross-check an authorized live service independently.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](../delivery.md#verification-contract) and attach the observations to the ticket.

## Documents to update

- `docs/specification/inference/README.md` and `docs/specification/inference/performance.md` for the behavior and public surface above.
- `docs/specification/inference/stories/performance.md` for RATE-01 and `docs/specification/stories.md` for its index row.
- `docs/adr/0007-service-counter-identity.md` and `docs/adr/README.md` for the inference decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for inference and `src/inference/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for RATE-01.
- `GLOSSARY.md` (time to first token, generation rate, KV cache).

## Integration evidence

The worktree passed python scripts/check.py for RATE-01, FIND-01, LIVE-01 and LIVE-02, 19 Hub and 14 native agent Blood tests and the documentation check. The integrated 4e916c2 passed all five RATE-01 cases. python scripts/live.py RATE-01 exercised a controlled vLLM metrics endpoint and Chromium. .artifacts/RATE-01/ records 42 then 10 tokens/s, an insufficient count of 19, 150 ms for 20 first tokens and an unavailable rate after reset. Independent real model verification remains open.

[Integration proof and pending physical checks](../proof.md)
