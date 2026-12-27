# Inference glossary fragment

Terms owned by the `inference` capability for `### Inference` under `## Language` in `GLOSSARY.md`.

## Language

### Inference

**Time to first token**:
Elapsed time from a request to its first generated token. The dashboard estimates the 95th percentile over one uninterrupted minute when at least 20 first tokens arrive within bounded latency intervals.
_Avoid_: latency (ambiguous with total request duration or network round-trip time)

**Generation rate**:
Number of new output tokens generated each second by an engine or eligible service.
_Avoid_: throughput (ambiguous with request rate or network bandwidth)

**KV cache**:
Memory an inference engine reserves to reuse attention keys and values, shown as the percentage in use.
_Avoid_: RAM (unified host memory shared by CPU and GPU)
