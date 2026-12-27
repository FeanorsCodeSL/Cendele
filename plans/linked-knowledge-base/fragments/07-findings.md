# Inference findings fragment

Code defects and test-coverage gaps verified against `src/inference/**` and `tests/**` during T07.

## Product code defects

None found. All seven files under `src/inference/` (`package.blood`, `feature.json`, `series.blood`, `histogram.blood`, `panel.blood`, `assets/inference.js`, `assets/inference.css`) were verified against the derivation rules, bounds, and browser rendering behavior with zero product defects.

## Test and UI coverage gaps

1. **No distinct unavailability reason emitted or asserted for withheld first-token latency**
   - **Evidence:** `src/inference/series.blood:4-11`, `src/inference/assets/inference.js:62-66`, `tests/cases/RATE-01.py:104-158`, `tests/live/RATE-01.py:61-72`
   - **Effect:** The prior `RATE-01` story claimed that with too few observations, a reset, or a gap, the administrator sees why an estimate is unavailable. In code, `InferenceEngine` carries only `first_count` and `p95_ms` with no reason field; `inference.js` shows `"Insufficient data"` whenever `first_count == null || first_count < 20` (treating fewer than 20 observations, incomplete 60-second windows, gaps, and resets identically) and `"Unavailable"` whenever `first_count >= 20` and `p95_ms == null` (treating open-ended `+Inf` percentiles, missing buckets, non-cumulative buckets, and conflicting duplicate buckets identically). Neither `tests/cases/RATE-01.py` nor `tests/live/RATE-01.py` asserts distinct unavailability reason messages.
2. **Untested browser panel states in `src/inference/assets/inference.js`**
   - **Evidence:** `src/inference/assets/inference.js:51-56,77-88,92-116`, `tests/live/RATE-01.py:57-72`
   - **Effect:** While Hub derivation for multi-engine sums, conflicts, resets, gaps, `+Inf` withholding, and `inference.totals` is covered by `series_tests.blood`, `histogram_tests.blood`, `tests/cases/RATE-01.py`, and `tests/cases/VIEW-01.py`, the live Chromium test (`tests/live/RATE-01.py`) covers only a single-engine live card (`42 tokens/s`, `37.5%`, `3 waiting`, two aliases in one card, slowdown to `10 tokens/s`, `19 first tokens` / `Insufficient data`, `20 first tokens` / `150 ms`, and reset / `Unavailable` rate). Automated browser checks do not yet exercise per-metric `Stale · N s` warnings (`age >= 3000 ms`), `Unavailable` P95 when `first_count >= 20` and `p95_ms == null`, `Count unavailable`, multi-engine `[data-inference-summary]`, empty-engine `Service unavailable`, agent fallback notices (`<Agent> · Gap` and `<Agent> · No service readings`), Spark detail page filtering (`[data-inference="<id>"]`), historical selection (`cendele:selection`) and `.inference-selection`, or `[data-inference-totals]` rendering.
