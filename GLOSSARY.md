# Glossary

The language of Cendelë: the words its users, its documentation and its code share. A term another repository owns is linked to that repository's glossary, not defined here. Type names are not terms; the [system specification](docs/specification/README.md) names them.

## Language

### Monitoring

**Hub**:
The service that receives readings, keeps the rolling history and serves the dashboard to browsers.
_Avoid_: dashboard (only the browser view)

**Agent**:
The read-only process on one monitored Spark that samples its local measurements and sends them to the Hub.
_Avoid_: worker (an inference role)

**Cluster**:
A group of Sparks observed together. Membership alone does not establish how many independent models are serving requests.
_Avoid_: model (an inference workload)

**Gap**:
A time interval with no valid measurement. A measured zero is a valid observation.
_Avoid_: idle (an observed absence of activity)

**Stale**:
A reading whose last update is too old to represent the current value. Other sensors on the same Spark may still report.
_Avoid_: offline (a machine whose agent has stopped reporting)

**Offline**:
The Hub has stopped receiving reports from a Spark’s agent for the configured interval.
_Avoid_: powered off (the Hub cannot infer the cause)

### Access

**Issuer**:
The Hub’s private certificate authority. A browser or agent trusts its public certificate and recognizes a renewed serving certificate from the same Hub.
_Avoid_: serving certificate (the short-lived leaf certificate that rotates under the issuer)

**Session**:
The authenticated period after administrator sign-in during which the Hub accepts that browser’s protected requests until sign-out, twelve-hour expiry, or eviction when a new sign-in exceeds the Hub’s 32-session capacity.
_Avoid_: agent session (the separate reporting session opened by a paired Spark agent)

### Registration

**Pairing code**:
A one-use secret valid for ten minutes that authorizes one Spark to receive its own permanent identity and bearer credential.
_Avoid_: token (the permanent bearer credential issued after pairing)

**Agent identity**:
The Hub’s permanent identifier for a Spark. Replacing a lost credential keeps this identifier.
_Avoid_: IP address (a network address can change or match the Hub host)

### Hardware

**Unified memory**:
The single physical memory pool shared by a Spark’s CPU and GPU, reported once rather than split into host RAM and GPU memory.
_Avoid_: VRAM (dedicated GPU memory separate from system RAM)

**Memory pressure**:
The percentage of time over the observed ten-second interval during which at least one task stalled waiting for memory.
_Avoid_: memory usage (allocated bytes rather than stall time)

**Cendelë memory**:
The physical memory the agent process occupies on its Spark, including system libraries it shares with other programs.
_Avoid_: unified memory (the whole machine's pool), Hub memory (a separate process)

### History

**Observation slot**:
One second on the Hub’s monotonic timeline. Each Spark holds at most one visible point or a gap at that second.
_Avoid_: tick (an agent’s local monotonic sample counter)

**Awaiting data**:
The state of a registered Spark that has not yet sent an admitted report to the current Hub process.
_Avoid_: offline (a Spark that stopped reporting after earlier contact)

### Discovery

**Serving endpoint**:
A canonical local IP address and port at which an inference service answers requests on a Spark.
_Avoid_: model (the workload served at the endpoint)

**Alias**:
An additional safe display name advertised for the same served model at a serving endpoint.
_Avoid_: service (an independent endpoint or deployment)

**Service generation**:
One continuous observed run of a serving endpoint whose engine counters share a single identity until a restart, reset, model change, or missed tick rotates it.
_Avoid_: session (the agent-to-Hub reporting generation or browser login)

### Inference

**Engine**:
The program that serves a model, such as vLLM, SGLang or Ollama. One Spark can run several.
_Avoid_: model (what the engine serves), service (one endpoint of an engine)

**In progress**:
Requests an engine is working on now, including those whose prompt it is still reading.
_Avoid_: active (ambiguous with GPU activity)

**Averaged speed**:
Tokens of requests finished in the last minute divided by 60 seconds, shown for an engine that counts tokens only when a request finishes.
_Avoid_: generation rate (measured while tokens are generated)

**Time to first token**:
Elapsed time from a request to its first generated token. The dashboard estimates the 95th percentile over one uninterrupted minute when at least 20 first tokens arrive within bounded latency intervals.
_Avoid_: latency (ambiguous with total request duration or network round-trip time)

**Generation rate**:
Number of new output tokens generated each second by an engine or eligible service.
_Avoid_: throughput (ambiguous with request rate or network bandwidth)

**KV cache**:
Memory an inference engine reserves to reuse attention keys and values, shown as the percentage in use.
_Avoid_: RAM (unified host memory shared by CPU and GPU)

### Membership

**Serving Spark**:
A registered Spark running an available inference serving endpoint that can coordinate with worker Sparks.
_Avoid_: head (internal code identifier; write Serving Spark in text for people)

**Inferred match**:
A group of a Serving Spark and one or more workers backed by unique fresh address ownership, reversed coordination socket tuples, and three consecutive matching observations.
_Avoid_: confirmed match (accepted manually by the administrator)

**Confirmed match**:
An uncertain worker match that the administrator accepted for a specific Serving Spark, endpoint, service generation, primary model, evidence digest, and worker set.
_Avoid_: permanent group (a confirmation invalidates when the deployment or evidence changes)

**Dismissed match**:
An uncertain worker match that the administrator chose to keep separate as an eligible deployment until the evidence, participants, model, or service generation changes.
_Avoid_: ignored service (a dismissed deployment remains eligible for totals)

### Overview

**Selected second**:
The Hub observation slot shared by the overview and Spark detail pages until the administrator returns to live readings or the slot leaves the retained window.
_Avoid_: selected tick (an agent-side source counter, not a Hub observation slot)

### Measurement

**Matched pair**:
A baseline trial with monitoring off and its equivalent trial with monitoring on under the same controlled conditions, paired in execution order to measure monitoring overhead.
_Avoid_: run (one half of a pair or a single trial)

**Placement**:
The host role where the Hub container runs during a comparison, either TrueNAS or one of the monitored Sparks.
_Avoid_: cluster (the three Sparks observed together)

**Rehearsal**:
An offline comparison over synthetic trial records that exercises the comparison CLI and report checks without measuring physical inference or establishing hardware performance.
_Avoid_: benchmark (authorized physical-hardware measurements)
