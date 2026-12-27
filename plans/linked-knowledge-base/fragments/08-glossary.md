# Fragment 08: Membership glossary terms

Terms owned by `membership` for `## Language` → `### Membership` in `GLOSSARY.md`.

## Terms

### Membership

**Serving Spark**:
A registered Spark running an available inference serving endpoint that can coordinate with worker Sparks.
_Avoid_: head (internal code identifier; use Serving Spark in user-facing text)

**Inferred match**:
A group of a Serving Spark and one or more workers backed by unique fresh address ownership, reversed coordination socket tuples, and three consecutive matching observations.
_Avoid_: confirmed match (accepted manually by the administrator)

**Confirmed match**:
An uncertain worker match that the administrator accepted for a specific Serving Spark, endpoint, service generation, primary model, evidence digest, and worker set.
_Avoid_: permanent group (a confirmation invalidates when the deployment or evidence changes)

**Dismissed match**:
An uncertain worker match that the administrator chose to keep separate as an eligible deployment until the evidence, participants, model, or service generation changes.
_Avoid_: ignored service (a dismissed deployment remains eligible for totals)
