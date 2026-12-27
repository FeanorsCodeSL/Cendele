# Measurement coverage fragment (T10)

Mapping of every prior passage in `docs/specification/measurement/README.md`, `docs/specification/measurement/comparison.md`, `docs/specification/measurement/stories/comparison.md`, `docs/adr/0009-paired-overhead-evidence.md`, and `tests/hardware/protocol.md` to its destination after `T10`.

## Prior `docs/specification/measurement/README.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| `## What it owns` (offline comparison of aggregate trials from both placements) | `moved` | `docs/specification/measurement/README.md#what-it-owns` (expanded with `cendele measure compare`, `src/measurement/**`, and `tests/hardware/protocol.md`) |
| `## How it behaves` (paired off/on, grouping, target misses, incomplete vs zero, protocol link) | `moved` | `docs/specification/measurement/README.md#how-it-behaves` (each rule linked to `comparison.md` anchors and `tests/hardware/protocol.md`) |
| `## Where to change it` (`main.blood`, `report.blood`, format/protocol consistency) | `moved` | `docs/specification/measurement/README.md#where-to-change-it` (`Change \| Start in` table naming all 5 `src/measurement/*.blood` files and `tests/hardware/protocol.md`) |
| `## Source and verification` (inline links to `package.blood`, `stories/comparison.md`, `verify.md`) | `moved` | `docs/specification/measurement/README.md#source-and-verification` (`Behavior \| Implementation \| Tests` table naming all source files and tests; `stories/comparison.md` stays indexed from `docs/specification/stories.md`) |
| `## Outcomes to preserve` (inconclusive explanation, resource numbers and rehearsal vs real inference) | `moved` | `docs/specification/measurement/README.md#outcomes-to-preserve` (3-column table with proving tests) and `docs/specification/measurement/comparison.md#limits` |
| `## Surface` (`cendele measure compare --input TRIALS --output REPORT`) | `moved` | `docs/specification/measurement/README.md#surface` (4-column table with authorization, exclusive `0600` creation, stdout/stderr, and exit codes `0`/`1`/`2`) |
| `## Architectural decisions` (`0009-paired-overhead-evidence.md`) | `moved` | `docs/specification/measurement/README.md#architectural-decisions` |
| `## Topics` entry `Compare trial records` (`comparison.md`) | `moved` | `docs/specification/measurement/README.md#topics` (with one-line summary) |
| `## Topics` entry `Product contract` (`stories/comparison.md`) | `dropped` | Product contracts belong in `docs/specification/stories.md`, not under capability `## Topics`, per the linked knowledge base standard |

## Prior `docs/specification/measurement/comparison.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| Opening CLI command, protocol link, no network/Hub dependency | `moved` | `docs/specification/measurement/comparison.md` opener, `#flow`, `#cli-and-input-validation`, and `#limits` (declarative present tense with ADR `0009` link) |
| `## Input` bounds (4 MiB regular file, JSON array, 1–512 trials, <= 64 costs, <= 256-byte trimmed non-control labels, `null` unknown, nonnegative whole counts/bytes, `>= 1e-6` elapsed time, `<= 1e15` floats) | `moved` | `docs/specification/measurement/comparison.md#cli-and-input-validation`, `#trial-assessment-and-resource-targets`, and `#limits` (separating exit-`2` hard rejections from exit-`0` `invalid_elapsed_s`) |
| `## Input` prohibition on writing credentials, raw requests, or prompts | `linked` | Owned by `tests/hardware/protocol.md` (collection procedure); linked from `comparison.md` opener |
| `## Input` trial fields table (`placement`, `scenario`, `pair`/`order`/`enabled`, condition labels, `elapsed_s`/`samples`/`missed`, `requests`/`generation_tps`/`first_token_ms`, `costs`) | `moved` | `docs/specification/measurement/comparison.md#cli-and-input-validation`, `#trial-assessment-and-resource-targets`, and `#grouping-and-comparison` with exact Blood types (`Trial`, `Cost`) |
| Cost observation fields and required scope table (`Disabled`, `Enabled`, `Empty Hub`) | `moved` | `docs/specification/measurement/comparison.md#cli-and-input-validation` and `#trial-assessment-and-resource-targets` (adding duplicate `(kind, name)`, `steady_mib > peak_mib`, `-0` vs `-2` browser rules, and optional `host` on `empty_hub`) |
| `## Read the report` paragraph 1 (`trials`, `rx_bps`/`tx_bps`, strict `>=` targets on `agent` and `empty_hub`, peak vs steady, unknown vs zero) | `moved` | `docs/specification/measurement/comparison.md#trial-assessment-and-resource-targets` (with exact rate formulas and non-invalidating target-miss rule) |
| `## Read the report` paragraph 2 (`groups`, 0-based indices, null missing half, `enabled - disabled` deltas, spreads, reasons, comparability vs provenance/negligible impact, missing scenarios) | `moved` | `docs/specification/measurement/comparison.md#grouping-and-comparison` and `#limits` (with minimum 3 pairs, `duplicate_half` null index, `changed_elapsed_s`, `idle-*` null deltas, `non_alternating_order`, `has_empty_hub`, and pair-reason propagation) |

## Prior `tests/hardware/protocol.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| Operator authorization, stop conditions, restoration, state preservation, external report storage, and secret/prompt collection ban | `moved` | `tests/hardware/protocol.md` opening procedure (preceded by line-2 breadcrumb and scope-first opener) |
| `## Establish comparable conditions` steps 1–3 (run identity, fixed conditions/thermal/warm-up/invalid runs, Hub/agent placement and live checks) | `moved` | `tests/hardware/protocol.md#establish-comparable-conditions` steps 1–3 |
| `## Establish comparable conditions` step 4 (scenarios, timed monitoring outage, 900 s window, reconnect, "identical elapsed intervals in both halves") | `moved` | `tests/hardware/protocol.md#establish-comparable-conditions` step 4 (corrected to require identical elapsed intervals across both halves and across every matched repetition in a group) |
| `## Establish comparable conditions` step 5 (3 alternating pairs, baseline/monitored setup, sign-in/cold start, tab visibility, 5 sign-ins peak/retained memory, "empty Hub trial on each host") | `moved` | `tests/hardware/protocol.md#establish-comparable-conditions` step 5 (corrected from "on each host" to one empty Hub trial per placement, `truenas` and `spark`, with matching `hardware`) |
| `## Measure without hiding costs` bullet 1 (monotonic time, counter diffs, request/sample/missed logging, tick-to-timeline check, outage vs unplanned loss) | `moved` | `tests/hardware/protocol.md#collect-hardware-and-workload-counters` |
| `## Measure without hiding costs` bullet 2 (Linux `/proc/PID/status` RSS/HWM, mapped libraries/TLS, children/restarts; CPU percent formula) | `moved` | Linux sampling steps kept in `tests/hardware/protocol.md#collect-hardware-and-workload-counters`; CPU rate formula moved to `docs/specification/measurement/comparison.md#trial-assessment-and-resource-targets` and `linked` |
| `## Measure without hiding costs` bullet 3 (transport-boundary RX/TX capture, encapsulation/loopback; `wire_kib_s` formula and missing-direction rule) | `moved` | Capture steps kept in `tests/hardware/protocol.md#collect-hardware-and-workload-counters`; wire rate formula and missing-direction rule moved to `docs/specification/measurement/comparison.md#trial-assessment-and-resource-targets` and `linked` |
| `## Measure without hiding costs` bullet 4 (writes, process/container/host totals, cgroup v2 files, separate browser tree, avoiding double-counting) | `moved` | `tests/hardware/protocol.md#collect-hardware-and-workload-counters` |
| `## Measure without hiding costs` bullet 5 (independent workload driver, generation tokens/s, first-token P95, consistent accounting, cross-check, no dashboard baseline substitution) | `moved` | `tests/hardware/protocol.md#collect-hardware-and-workload-counters` |
| `## Interpret the comparison` (CLI encoding, report inspection, artifact retention, degradation investigation, host restoration) | `linked` | Encoding and report interpretation linked to `docs/specification/measurement/comparison.md`; artifact retention, degradation escalation, and host restoration kept in `tests/hardware/protocol.md#package-and-close-out` |
| `## Interpret the comparison` claim "An inconclusive comparison needs another matched trial" | `dropped` | Contradicted `src/measurement/report.blood:88` (pair reasons propagate to the group); replaced in `tests/hardware/protocol.md#package-and-close-out` with removing or replacing failed pairs before re-running |

## Prior `docs/specification/measurement/stories/comparison.md` and `docs/adr/0009-paired-overhead-evidence.md`

| Prior passage | Disposition | Destination or reason |
|---|---|---|
| Prior `stories/comparison.md` story sentence and four summary bullets (`COST-01`) | `moved` | `docs/specification/measurement/stories/comparison.md` rewritten to standard breadcrumb, scope line, `**Story.**`, nine plain-language `- **ACn:** Given/when/then` criteria (`AC1`–`AC9`), and per-AC `## Test contract` |
| Prior `docs/adr/0009-paired-overhead-evidence.md` two body paragraphs and partial `Governs` line | `moved` | `docs/adr/0009-paired-overhead-evidence.md` merged into one paragraph adding target-miss preservation rationale and updated `Governs` line including `src/measurement/{main,records,report,resources}.blood` |
