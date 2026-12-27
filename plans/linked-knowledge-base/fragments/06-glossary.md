# Glossary fragment · Discovery

Terms owned by `discovery` for `GLOSSARY.md` (`## Language` -> `### Discovery`).

## Language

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
