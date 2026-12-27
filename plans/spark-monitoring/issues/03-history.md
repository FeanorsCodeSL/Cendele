# T3 — Keep an honest rolling timeline through outages

Status: Integrated

Branch: t3-history

Worktree: .worktrees/t3-history

Session: spark-monitoring

Render memory history and status from admitted observations. Expire by elapsed Hub time even when nobody watches. Add gap-preserving history, cursor recovery, offline detection and browser disconnect warnings. Keep registration on restart. Bound slow-consumer work and refuse delayed generations.

- Mapped User Stories — LIVE-01, LIVE-02
- Blocked by: T2
- Own `src/history/package.blood`, `src/history/window.blood`, `src/history/freshness.blood`, `src/history/snapshot.blood`, `src/history/assets/history.js`, `tests/cases/LIVE-01.py` and `tests/live/LIVE-01.py`, `tests/cases/LIVE-02.py` and `tests/live/LIVE-02.py`.
- Contract — Implement `History` and the cursor extension of `GET /api/v1/snapshot` via the registered provider. Expose read-only series windows and freshness for every `SeriesKey`, a selected-second lookup and a reset event on cursor invalidation. Retain the latest-only response for first contact. The deterministic clock is injected only in test builds. Define browser selection events and an extension for derived series computed on admission, including a bounded 60-interval working window per service.

## Verification

- LIVE-01 Gate 1 — `python scripts/check.py LIVE-01`. Advance a clock through 901 one-second observations. Retain the newest 900, evict the oldest and keep the same collection rate with zero, one and two tabs. Reject duplicate or older reports. Restart with all registrations and settings but empty charts. Vary receipt jitter by less than a second, handle a collision and a slow viewer, and reset an expired or pre-restart cursor. Confirm no telemetry reaches disk.
- LIVE-01 Gate 2 — `python scripts/live.py LIVE-01`. Open two tabs on the same Spark. Compare their timestamps and the report count over one minute. Watch the oldest point expire after fifteen minutes. Restart the disposable Hub and capture retained names and an initially empty history.
- LIVE-02 Gate 1 — `python scripts/check.py LIVE-02`. Use a measured zero, then omit one sensor for 2, 3 and 10 seconds while reports continue. Only the sensor goes stale. Stop all reports for 9 then 10 seconds. Only the latter marks the machine offline. Resume without filling missed seconds. Distinguish a newly paired Spark and a browser losing the Hub from a disconnected Spark.
- LIVE-02 Gate 2 — `python scripts/live.py LIVE-02`. Pause one test sensor, then pause its agent, then restore both. Capture the three-second and ten-second changes, a still-reporting peer and the gap left after recovery. Interrupt the browser connection separately and capture the Hub warning.
- Run `python scripts/docs/check_knowledge_base.py` and require exit 0. Apply the [verification contract](../delivery.md#verification-contract) and attach the observations to the ticket.

## Documents to update

- `docs/specification/history/README.md` and `docs/specification/history/window.md` for the behavior and public surface above.
- `docs/specification/history/stories/window.md` for LIVE-01, LIVE-02 and `docs/specification/stories.md` for its index row.
- `docs/adr/0003-receipt-time-window.md` and `docs/adr/README.md` for the history decision.
- `docs/specification/README.md`, `docs/specification/implementation.md` and `docs/REPO_NAVIGATION_MAP.md` for history and `src/history/**` including any owned files outside `src/`.
- `docs/agents/verify.md` for LIVE-01, LIVE-02.
- `GLOSSARY.md` (observation slot, awaiting data).

## Integration evidence

After syncing hardware, python scripts/check.py passed LIVE-01, LIVE-02, HOST-01 and PAIR-01. The integrated b9e95c8 passed LIVE-01 again. The documentation check passed. The Chromium journey python scripts/live.py LIVE-02 confirmed a ten-second gap and separate browser recovery (.artifacts/LIVE-02/). Its controlled reporter now advances monotonically even after an early wake. The full wall-clock LIVE-01 journey is reserved for independent verification.

[Integration proof and pending physical checks](../proof.md)
