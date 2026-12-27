# History glossary fragment

Terms owned by `history` for `### History` under `## Language` in `GLOSSARY.md`.

## Terms

### History

**Observation slot**:
One second on the Hub's monotonic timeline. Each Spark holds at most one visible point or a gap at that second.
_Avoid_: tick (an agent's local monotonic sample counter)

**Awaiting data**:
The state of a registered Spark that has not yet sent an admitted report to the current Hub process.
_Avoid_: offline (a Spark that stopped reporting after earlier contact)
