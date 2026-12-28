# Compare trial records
[Measurement](README.md) · [System specification](../README.md)

Rules for the offline `cendele measure compare` CLI, input validation, resource rate calculations, target checks, pairing, and output `Report` schema; read this topic when modifying `src/measurement/` or encoding aggregate trial JSON. Physical-hardware collection follows the [trial protocol](../../../tests/hardware/protocol.md), and the [paired overhead decision](../../adr/0009-paired-overhead-evidence.md) governs the comparison design.

## Flow

1. `main()` in `src/measurement/main.blood` verifies that `std.os.args()` contains exactly six tokens in order: `measure`, `compare`, `--input`, `TRIALS`, `--output`, `REPORT`. Any mismatch prints the usage line to stderr and exits `2`.
2. `main()` reads `TRIALS` via `std.sys.Fs.read_regular_bounded(args[3], 4194304)` without modifying the file. An unreadable, missing, non-regular, or over-4-MiB file prints an error to stderr and exits `1`.
3. `main()` decodes the bytes as `Vec<Trial>` (`src/measurement/records.blood`), verifies `1 <= trials.len() <= 512`, and checks `valid_trial(trials[i])` for every trial in order. Any decode, count, or validation failure prints an error to stderr and exits `2` without opening `REPORT`.
4. `compare(trials)` in `src/measurement/report.blood` runs `assess(trial)` (`src/measurement/resources.blood`) on each `Trial` in acquisition order to build `Report.trials`, appending `"duplicate_empty_hub"` when an `empty_hub` trial repeats an earlier `(placement, pair)` key.
5. `compare(trials)` calls `summarize()` once per distinct `(placement, scenario)` among non-`empty_hub` trials in order of first appearance, pairing baseline and monitored halves via `find_halves()`, checking alternation, controlled conditions, scopes, minimum matched pairs, and placement `empty_hub` validity, and computing `Spread` values.
6. `main()` serializes the `Report` with `std.json.encode_pretty` and writes `REPORT` via `write_report()`, which stages the complete JSON in a private mode-`0600` sibling temporary file (`std.sys.AtomicFile.create_os(..., 384)`), closes it, publishes it exclusively to `REPORT` with `std.sys.Fs.link_os` (failing without modifying an existing destination), and removes the temporary file on a best-effort basis. An existing path or staging/write/close/link I/O error prints an error to stderr and exits `1`; success leaves stdout empty and exits `0`.

## CLI and input validation

`src/measurement/main.blood` enforces strict positional arguments: `args[0] == "measure"`, `args[1] == "compare"`, `args[2] == "--input"`, `args[3]` is `TRIALS`, `args[4] == "--output"`, and `args[5]` is `REPORT`. Reordering `--output` before `--input` or passing extra or missing tokens exits `2`.

Exit codes from `src/measurement/main.blood`:

| Exit code | Cause |
|---|---|
| `0` | Valid `Vec<Trial>` compared and pretty-printed `Report` written to new `REPORT` file (stdout empty). |
| `1` | Input `TRIALS` read or 4 MiB bound error, or output `REPORT` staging, write, close, or exclusive link (including existing path) I/O error. Because `write_report()` stages and closes a private sibling temporary file before linking `REPORT`, `REPORT` is never created in a partial state and `write_report()` never unlinks `REPORT` itself; failed write, close, or link paths close the staging descriptor and perform best-effort removal of only the temporary file, discarding cleanup errors so the original I/O error is never masked. |
| `2` | Invalid CLI token count or order, JSON decode error into `Vec<Trial>`, trial count outside `1`–`512`, or `valid_trial` failure (1-based trial index reported on stderr). |

`src/measurement/records.blood` defines the input structs `Trial` and `Cost`:

| Struct and field | Blood type | Meaning and hard-validation constraint |
|---|---|---|
| `Trial.pair` | `str` | Required label identifying a matched pair within `(placement, scenario)` or an `empty_hub` trial within `placement`. |
| `Trial.order` | `u64` | Required execution position within the pair: `1` or `2`. |
| `Trial.placement` | `str` | Required Hub host placement: `"spark"` or `"truenas"`. |
| `Trial.scenario` | `str` | Required scenario: `"idle-0"`, `"idle-2"`, `"steady-0"`, `"steady-2"`, `"outage-0"`, `"outage-2"`, or `"empty_hub"`. |
| `Trial.hardware`, `model`, `workload`, `prompt_mix`, `warmup` | `str` | Required controlled-condition labels. |
| `Trial.enabled` | `bool` | Required flag: `false` for baseline (monitoring off), `true` for monitored or `empty_hub`. |
| `Trial.elapsed_s` | `Option<f64>` (`= .None`) | Optional elapsed wall seconds; finite float in `[0.0, 1e15]` when present. |
| `Trial.samples`, `missed`, `requests` | `Option<u64>` (`= .None`) | Optional non-negative whole counts (independent samples, missed expected observations, completed requests). |
| `Trial.generation_tps`, `first_token_ms` | `Option<f64>` (`= .None`) | Optional generated tokens/s and first-token P95 latency in ms; finite float in `[0.0, 1e15]` when present. |
| `Trial.costs` | `Vec<Cost>` (`= Vec.new()`) | At most `64` resource cost entries. |
| `Cost.kind` | `str` | Required role kind: `"agent"`, `"hub"`, `"empty_hub"`, `"browser"`, `"host"`, or `"container"`. |
| `Cost.name` | `str` | Required stable scope label within `kind`. |
| `Cost.peak_mib`, `steady_mib`, `cpu_s` | `Option<f64>` (`= .None`) | Optional peak/steady resident memory in MiB and user+system CPU seconds; finite float in `[0.0, 1e15]` when present. |
| `Cost.rx_bytes`, `tx_bytes`, `written_bytes` | `Option<u64>` (`= .None`) | Optional non-negative interval byte deltas. |

Exit-`2` hard rejections (`std.json.decode_bytes<Vec<Trial>>` and `valid_trial` in `src/measurement/records.blood`) reject malformed or out-of-range inputs before comparison begins:

- JSON that is not an array of `Trial` objects, lacks required fields, or supplies negative or fractional numbers for `u64` fields fails decoding.
- Trial array length `< 1` or `> 512` fails in `main()`.
- `valid_label` rejects `Trial.pair`, `hardware`, `model`, `workload`, `prompt_mix`, `warmup`, and `Cost.name` when empty, longer than `256` UTF-8 bytes, untrimmed (`label.trim() != label`), or containing control characters `< 32` or `127..=159`.
- `valid_trial` rejects `order` outside `{1, 2}`, `placement` outside `{"spark", "truenas"}`, `scenario` outside the seven allowed names, `costs.len() > 64`, or `Cost.kind` outside the six allowed kinds.
- `valid_measure` rejects any present `f64` field (`elapsed_s`, `generation_tps`, `first_token_ms`, `peak_mib`, `steady_mib`, `cpu_s`) that is non-finite, `< 0.0`, or `> 1e15`. Absent or `null` optional fields pass `valid_trial` and are evaluated during exit-`0` assessment.

## Trial assessment and resource targets

`assess(trial)` in `src/measurement/resources.blood` converts each validated `Trial` into `Reading { trial, resources, reasons }` without failing the CLI (exit `0`). Every `Cost` produces one `Resource { kind, name, cpu_percent, rx_bps, tx_bps, wire_kib_s, misses, unknown }` in input order.

Per-trial assessment reasons appended to `Reading.reasons`:

| Reason | Trigger condition |
|---|---|
| `invalid_elapsed_s` | `elapsed_s` is `null` or `< 1e-6` seconds (`0.000001`). |
| `missing_samples` | `samples` is `null` or `0`. |
| `invalid_missed` | `missed` is `null`, or `enabled == false` with `missed != 0`. |
| `invalid_empty_hub` | `scenario == "empty_hub"` and (`enabled == false` or `order != 1`). |
| `unexpected_inference` | `scenario` starts with `"idle-"` or equals `"empty_hub"`, and `requests != 0` (including `null`), present `generation_tps != 0.0` (both `null` and `0.0` pass), or `first_token_ms` is non-null. |
| `insufficient_requests` | `scenario` is `steady-*` or `outage-*` and `requests` is `null` or `< 20`. |
| `missing_inference` | `scenario` is `steady-*` or `outage-*` and either `generation_tps` or `first_token_ms` is `null`. |
| `incomplete_costs` | `complete_scopes(trial)` returns `false`, or any `Cost` has `null` for any of `peak_mib`, `steady_mib`, `cpu_s`, `rx_bytes`, `tx_bytes`, `written_bytes`, or has `steady_mib > peak_mib` (defaulting `null` to `0.0`). |
| `duplicate_empty_hub` | Added by `compare()` in `src/measurement/report.blood` when an `empty_hub` trial repeats an earlier `(placement, pair)` combination. |

`complete_scopes(trial)` in `src/measurement/resources.blood` enforces exact scope rules across all six `Cost.kind` values (`host`, `agent`, `hub`, `empty_hub`, `container`, `browser`):

- Duplicate `(kind, name)` keys (`"${cost.kind}/${cost.name}"`) within a trial fail `complete_scopes`.
- `scenario == "empty_hub"` requires `empty_hub == 1`, `container >= 1`, `agent == 0`, `hub == 0`, and `browser == 0`, while permitting zero or more distinct `host` entries.
- Non-`empty_hub` scenarios require `host >= 3` on `"spark"`, `host >= 4` on `"truenas"`, and `empty_hub == 0`.
- Disabled (`enabled == false`) non-`empty_hub` trials allow only `host` entries (`hosts == trial.costs.len()`).
- Enabled (`enabled == true`) non-`empty_hub` trials require `agent == 3`, `hub == 1`, `container >= 1`, `browser == 0` for `*-0` scenarios, and `browser >= 1` for `*-2` scenarios.

`resource(cost, elapsed)` in `src/measurement/resources.blood` calculates derived rates only when `elapsed >= 1e-6` (otherwise all four rate fields remain `null`):

- `cpu_percent = 100.0 * cpu_s / elapsed_s` when `cpu_s` is present (`100.0` represents one full core).
- `rx_bps = rx_bytes / elapsed_s` when `rx_bytes` is present.
- `tx_bps = tx_bytes / elapsed_s` when `tx_bytes` is present.
- `wire_kib_s = (rx_bytes + tx_bytes) / 1024.0 / elapsed_s` only when both `rx_bytes` and `tx_bytes` are present; a missing direction leaves `wire_kib_s` as `null`, whereas `0` in both directions yields `0.0`.

`target()` evaluates strict upper thresholds (`value >= limit` appends the key to `Resource.misses`; `null` appends the key to `Resource.unknown`) only on `agent` and `empty_hub` entries:

| `Cost.kind` | Target key | Measured value | Miss condition |
|---|---|---|---|
| `agent` | `rss` | `Cost.peak_mib` | `>= 10.0` MiB |
| `agent` | `cpu` | `Resource.cpu_percent` | `>= 0.5` % of one core |
| `agent` | `wire` | `Resource.wire_kib_s` | `>= 5.0` KiB/s |
| `empty_hub` | `rss` | `Cost.peak_mib` | `>= 30.0` MiB |

`host`, `hub`, `container`, and `browser` entries undergo no target checks (`misses` and `unknown` remain empty). Target misses never add reasons to `Reading.reasons`, `Pair.reasons`, or `Group.reasons`, so they do not invalidate a trial or change a group's `"matched"` status or inference deltas. Missing cost fields required by a target record both the target key in `Resource.unknown` and `"incomplete_costs"` on the trial; when all cost fields are present and valid but `elapsed_s` is `null` or `< 1e-6`, rate-derived targets (`cpu` and `wire`) record in `Resource.unknown` with `"invalid_elapsed_s"` alone (without `"incomplete_costs"`).

## Grouping and comparison

`src/measurement/report.blood` builds `Report { trials: Vec<Reading>, groups: Vec<Group> }`:

- `Group` holds `placement`, `scenario`, `status` (`"matched"` or `"inconclusive"`), `matched` (clean matched pair count), `reasons`, `pairs: Vec<Pair>`, `generation_delta_tps: Option<Spread>`, and `first_token_delta_ms: Option<Spread>`.
- `Pair` holds `pair`, `baseline: Option<u64>`, `monitored: Option<u64>` (0-based indices into `Report.trials`), `reasons`, `generation_delta_tps: Option<f64>`, and `first_token_delta_ms: Option<f64>`.
- `Spread` holds `{ min: f64, max: f64, mean: f64 }`.
- `empty_hub` trials appear in `Report.trials` and create no `Group`. Non-`empty_hub` trials create one `Group` per unique `(placement, scenario)` in first-appearance order.

Within `summarize()` for one `(placement, scenario)`:

1. Unique `pair` identifiers are processed in first-appearance order via `find_halves()`.
2. `find_halves()` scans every reading in the same `(placement, scenario)`. Starting at `position = 1` on the first trial of `pair` and incrementing `position` on every subsequent trial in that `(placement, scenario)`, every trial of `pair` must have `trial.order` in `{1, 2}`, and when more than one trial belongs to `pair` each trial must match `trial.order == position`; any violation adds `"invalid_order"` to `Pair.reasons` (catching swapped halves, interleaved pairs within the group, duplicate order values, and out-of-range order values, without flagging a lone surviving half whose counterpart is absent). All `Reading.reasons` from matching trials are deduplicated into `Pair.reasons`.
3. `find_halves()` adds `"missing_baseline"` when no disabled trial matches, `"missing_monitored"` when no enabled trial matches, and `"duplicate_half"` when either half appears more than once. `Pair.baseline` is set only when exactly one baseline matches, and `Pair.monitored` only when exactly one monitored trial matches; missing or duplicate halves leave the index `null`.
4. For every pair, `pair_baseline_order()` resolves the pair's baseline execution order (`1` or `2`) unless `Pair.reasons` contains `"invalid_order"` or `"duplicate_half"`: it reads `baseline.order` when `Pair.baseline` is present, or infers the complementary position (`2` when `monitored.order == 1`, `1` when `monitored.order == 2`) when only `Pair.monitored` is present. If the resolved order equals `previous_order`, `"non_alternating_order"` is added directly to `Group.reasons` (not `Pair.reasons`), and `previous_order` updates to the resolved order (or resets to `null` when the pair's order is indeterminate). Because `"non_alternating_order"` stays off `Pair.reasons`, clean complete pairs still increment `matched` and populate pair deltas and group `Spread` values while `Group.status` becomes `"inconclusive"`.
5. Only when both `Pair.baseline` and `Pair.monitored` are non-null:
   - `check_conditions(baseline, monitored)` compares `hardware` (`"changed_hardware"`), `model` (`"changed_model"`), `workload` (`"changed_workload"`), `prompt_mix` (`"changed_prompt_mix"`), `warmup` (`"changed_warmup"`), `elapsed_s` (`"changed_elapsed_s"`), and sorted `host` names (`scopes(trial, true)` → `"changed_scopes"`).
   - Once a matched pair sets `reference`, `check_conditions(reference_monitored, monitored)` compares the same six condition fields (including `elapsed_s` across repetitions) plus all sorted `(kind, name)` scopes (`scopes(trial, false)` → `"changed_scopes"`).
   - When `Pair.reasons` is empty, `reference` updates to the monitored index, `group.matched` increments by `1`, and — only if `generation_tps` and `first_token_ms` are all non-null on both halves — `Pair.generation_delta_tps = on_rate - off_rate` and `Pair.first_token_delta_ms = on_delay - off_delay` are recorded and added to the group spread inputs. Negative `generation_delta_tps` or positive `first_token_delta_ms` indicates slower inference. Valid `idle-0` and `idle-2` pairs have `first_token_ms == null`, so both `generation_delta_tps` and `first_token_delta_ms` stay `null` on every `Pair` and `Group`.
6. Every reason in `Pair.reasons` is deduplicated into `Group.reasons`, so a failed pair kept in the input leaves `Group.status` at `"inconclusive"` even when three other pairs match.
7. After all pairs in the group finish:
   - `group.matched < 3` appends `"fewer_than_three_pairs"` to `Group.reasons`.
   - When `group.matched >= 1` (`reference` is present), `has_empty_hub(readings, placement, reference.hardware)` requires at least one `empty_hub` reading for `placement` and requires every `empty_hub` reading for that `placement` to have empty `Reading.reasons` and matching `hardware`; otherwise `"incomplete_empty_hub"` is appended to `Group.reasons`. When `group.matched == 0`, `incomplete_empty_hub` is not checked.
   - `Group.status` becomes `"matched"` only when `Group.reasons` is empty; otherwise it stays `"inconclusive"`.
   - `Group.generation_delta_tps` and `Group.first_token_delta_ms` hold `Spread { min, max, mean }` over the matched pairs that produced deltas, or `null` when none did.

## Limits

- Input file: regular local file, maximum `4,194,304` bytes (`4 MiB`), unmodified by the CLI.
- Trials per file: `1` to `512`; `Cost` entries per trial: at most `64`.
- Labels (`pair`, `hardware`, `model`, `workload`, `prompt_mix`, `warmup`, `Cost.name`): `1` to `256` UTF-8 bytes, trimmed, no control characters `< 32` or `127..=159`.
- Present floating-point readings: finite and within `0.0` to `1e15`; valid `elapsed_s` for assessment and rate division is `>= 1e-6` seconds.
- Minimum completed requests for steady and outage scenarios: `20`; minimum matched pairs per group: `3`.
- Output creation: exclusive staging in a private mode-`0600` (`384`) sibling temporary file followed by `std.sys.Fs.link_os` and best-effort temporary-file removal; existing output paths fail without overwriting and exit `1`.
- Scope of evidence: a `"matched"` status confirms comparability of the supplied records only. It does not certify trial provenance or prove negligible inference impact, and missing scenarios require separate collection.

## Decision

[Compare inference with matched monitoring trials](../../adr/0009-paired-overhead-evidence.md)
