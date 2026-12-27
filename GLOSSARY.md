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

**Issuer**
The Hub’s private certificate authority. A browser trusts its public certificate and can recognize a renewed website certificate from the same Hub.

**Session**
The period after administrator sign-in during which the Hub accepts that browser’s protected requests.

### Registration

**Pairing code**
A one-use secret that authorizes one Spark to receive its own credential.

**Agent identity**
The Hub’s permanent identifier for a Spark. Replacing a lost credential keeps this identifier.

### Hardware

**Unified memory**
The shared physical memory used by the Spark’s CPU and GPU.

**Memory pressure**
The percentage of time that work stalled while waiting for memory over the observed interval.

### History

**Observation slot**
One second on the Hub timeline. A Spark can have one current point or a gap at that second.

**Awaiting data**
A registered Spark has yet to send a valid report to this Hub process.

### Discovery

**Serving endpoint**
A local address and port at which an inference service answers requests.

**Alias**
Another visible name for the same served model.

**Service generation**
One observed run of a service at an endpoint. Its counters share a continuous identity.

### Inference

**Time to first token**
Elapsed time from a request to the first generated token. The dashboard estimates the 95th percentile over one minute.

**Generation rate**
Number of new output tokens generated each second.

**KV cache**
Memory an inference engine reserves to reuse attention keys and values. The dashboard shows how much of that space is in use.

### Membership

**Inferred match**
A group of Sparks that supplied consistent evidence of running a model together.

**Confirmed match**
A proposed group that the administrator accepted for a specific deployment and worker set.

### Overview

**Selected second**
The moment shared by the overview and Spark details until the operator returns to live readings or the moment expires.

### Measurement

A **matched pair** is a baseline trial with monitoring off and its equivalent with monitoring on. A **placement** identifies the host that runs the Hub. A **rehearsal** uses controlled inputs to exercise reporting without measuring physical inference.
