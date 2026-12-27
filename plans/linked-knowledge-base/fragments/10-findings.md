# Measurement findings fragment (T10)

Verified product defects and test-coverage gaps found while auditing `src/measurement/**` and `tests/{blood/measurement,cases/COST-01.py,live/COST-01.py,support/measurement.py}`. Hand off to `plans/documentation-findings/investigation.md` for `/triage`; no product code or tests were modified.

## Verified code defects

### 1. Missing `order == 1` half triggers spurious `"invalid_order"`

- **Location:** `src/measurement/report.blood:105-115` (`find_halves`)
- **Effect:** When a pair is missing its first (`order == 1`) half and contains only its second (`order == 2`) half, `find_halves` initializes `position = 1` on the first seen trial of that pair and then checks `if row.trial.order != position` (`2 != 1`), adding a spurious `"invalid_order"` reason alongside `"missing_baseline"` (or `"missing_monitored"`).
- **Evidence:** In `src/measurement/report.blood:110-112`, `if position == 0 { position = 1 }` runs unconditionally before `if row.trial.order != position { include(mut pair.reasons, "invalid_order") }`. For example, `tests/cases/COST-01.py:72` slices `self.rows[1:]` (removing pair `"a"` baseline with `order == 1` and leaving its monitored half with `order == 2`), which triggers both `"missing_baseline"` and `"invalid_order"`.

### 2. Dropping one half of a middle pair breaks alternation tracking

- **Location:** `src/measurement/report.blood:67-71` (`summarize`)
- **Effect:** When a middle pair in an alternating sequence (for example, `a` with `baseline.order == 1`, `b` with `baseline.order == 2`, `c` with `baseline.order == 1`) is missing one half or has a duplicate half so `pair.baseline` or `pair.monitored` is `.None`, `previous_order` is never updated for pair `b`. Pair `c` is then compared against pair `a`'s `baseline.order == 1`, falsely adding `"non_alternating_order"` to `group.reasons` even though execution order alternated.
- **Evidence:** `src/measurement/report.blood:67-71` guards `if previous_order == .Some(baseline.order)` and `previous_order = .Some(baseline.order)` strictly inside `if pair.baseline is .Some(off) && pair.monitored is .Some(on)` rather than tracking or resetting alternation state across incomplete pairs.

### 3. Partial `.CreateNew` report file left behind on write error

- **Location:** `src/measurement/main.blood:45-51` (`write_report`)
- **Effect:** If `std.sys.Fs.write_all(file, report)` fails after `std.sys.Fs.open_mode_os(..., .CreateNew, 384)` creates the output file (for example, disk full or I/O error), `write_report` closes the file descriptor and fails without unlinking the partial file. A partial or empty report remains on disk and blocks a subsequent retry at the same path because `.CreateNew` refuses existing files. In addition, a close error inside the `catch` block (`std.sys.Fs.close(move file)?`) masks the original write error.
- **Evidence:** `src/measurement/main.blood:45-53` calls `open_mode_os(..., .CreateNew, 384)?`, then `write_all` with a `catch` block that only calls `close(move file)?` and `fail error`, with no unlink or temp-file-plus-rename cleanup.

## Test-coverage gaps

1. **Untested per-trial assessment reasons (`src/measurement/resources.blood:23-75`, `src/measurement/report.blood:41`):** Neither `tests/cases/COST-01.py` nor `tests/blood/measurement/measure/report_tests.blood` exercises `invalid_elapsed_s` (`< 1e-6` or `null`), `missing_samples` (`0` or `null`), `invalid_missed` (`null` or nonzero on a disabled trial), `invalid_empty_hub` (disabled or `order != 1`), `unexpected_inference` (nonzero `requests`/`generation_tps` or non-null `first_token_ms` on `idle-*` or `empty_hub`), `duplicate_empty_hub`, `steady_mib > peak_mib`, duplicate `(kind, name)` cost entries, forbidden `browser` on `*-0`, non-`host` costs on disabled trials, or `empty_hub` with optional `host` entries.
2. **Untested repetition and empty-Hub edge cases (`src/measurement/report.blood:92,117-155`):** No automated test exercises `changed_hardware`, `changed_prompt_mix`, `changed_warmup`, `changed_elapsed_s`, `missing_monitored`, `empty_hub` hardware mismatch, or a failing `empty_hub` alongside a valid one for the same placement.
3. **Untested CLI exit codes, bounds, and permissions (`src/measurement/main.blood:6-48`, `src/measurement/records.blood:35-63`):** `tests/cases/COST-01.py` checks generic non-zero rejection via `reject=True` without distinguishing exit `1` from exit `2`, and has no automated checks for the `4 MiB` input file limit, `0` or `> 512` trial count, `> 64` costs per trial, label bounds (`> 256` UTF-8 bytes, untrimmed whitespace, control characters `< 32` or `127..=159`), float upper bound `1e15`, swapped `--output`/`--input` flag order, or output file mode `0600`.
4. **Idle group coverage gap (`tests/cases/COST-01.py`, `tests/live/COST-01.py:45-48`):** No deterministic test in `tests/cases/COST-01.py` or `tests/blood/measurement/measure/report_tests.blood` covers `idle-0`/`idle-2`; `tests/live/COST-01.py:45-48` checks `group["first_token_delta_ms"] is not None` on idle scenarios but does not assert `group["generation_delta_tps"] is None`.
5. **Pending physical-hardware trials (`tests/hardware/protocol.md`, `plans/spark-monitoring/proof.md`):** `tests/live/COST-01.py` is an offline synthetic CLI rehearsal only; authorized physical-hardware trials across both TrueNAS and Spark placements remain unexecuted.
