# Investigation: Linked knowledge base for Cendelë

## Destination

Bring Cendelë's documentation into full compliance with the [linked knowledge base standard](../../docs/DOCUMENTATION_GOVERNANCE.md) so that `python scripts/docs/check_knowledge_base.py` exits `0` with no temporary exclusions, every one of the 12 reading criteria holds against the code, configuration, and tests, and every code defect or test-coverage gap found during verification is handed off to `plans/documentation-findings/investigation.md` for `/triage` without changing product code or tests.

## Decisions-so-far

- **Capability set (10 capabilities):** Keep the existing 10 folders under `docs/specification/` (`access`, `registration`, `hardware`, `history`, `discovery`, `inference`, `membership`, `overview`, `measurement`, `engineering`), which correspond one-to-one with `src/*` plus the reserved `engineering` capability.
- **User-facing flag:** Keep `"user_facing": true` in `docs/knowledge-base.json` because operators directly use Cendelë's HTTPS dashboard, agent CLI, and measurement CLI.
- **History homes:** Keep `"history_homes": ["docs/adr/**", "CHANGELOG.md", "plans/**"]`.
- **External state, generated copies, exclusions, and ticket key pattern:** Keep `"external_state": []`, `"generated": []`, final `"excluded": []`, and `"ticket_key_pattern": null`.
- **Vendored checker:** Keep `scripts/docs/check_knowledge_base.py` (version `1.0.0`, zero drift against the master copy, already invoked on every `scripts/check.py` and `scripts/live.py` run via `scripts/harness.py:56`).
- **Compliant skeleton routers:** `AGENTS.md`, `CLAUDE.md`, `README.md`, `docs/README.md`, `docs/DOCUMENTATION_GOVERNANCE.md`, and `docs/agents/{issue-tracker,triage-labels,domain}.md` meet the standard and need only targeted cross-link/index updates where downstream topics or triggers change.
- **Cross-repository references:** Keep the pinned revisions in `docs/specification/references.md` (`FeanorsCodeSL/feanors-dev-environment` at `a79aa14fbe294948b84d703dd18c6946c802ae35`, Blood `v0.0.24`, OpenSSL 3.0 `SSL_CTX_new`) and `docs/adr/0011-spark-driver-telemetry.md` (NVIDIA `open-gpu-kernel-modules` `580.196.07`).

## Open decisions

### Ready next

1. **Capability split and topic granularity (Criterion 2)**
   - **Question:** Keep the 10 capabilities (with one ownership line per folder below) and split the seven multi-behavior capability folders into focused one-behavior topics, or keep one comprehensive topic file per capability?
   - **Capability ownership lines:**
     - `access`: Private Hub state, local issuer, TLS renewal, administrator sign-in, session cookies, and the protected page shell (`src/access/**`, `deploy/hub/**`).
     - `registration`: One-time Spark pairing, permanent machine identities, the native agent lifecycle, observation admission, shared wire/hook contracts, and browser snapshot polling (`src/registration/**`, `deploy/agent/**`).
     - `hardware`: Bounded Linux memory/pressure/thermal probes, DGX Spark shared-driver vs NVML GPU selection, Ethernet/RDMA port rate calculation, and per-Spark hardware presentation (`src/hardware/**`).
     - `history`: Volatile 900-second Hub receipt-time window, cursor-paginated snapshots, contact/sensor freshness tracking, and the browser history cache (`src/history/**`).
     - `discovery`: Local vLLM binding allowlist, `/metrics` and `/v1/models` scraping, service generations, safe model naming, and netlink/proc coordination-peer diagnostics (`src/discovery/**`).
     - `inference`: Per-engine throughput, queue depth, KV cache occupancy, 60-second first-token P95 latency estimation, eligible cluster totals, and browser performance cards (`src/inference/**`).
     - `membership`: Corroborated worker grouping, 3-tick streaks, competing-head detection, administrator match review, and persisted match choices (`src/membership/**`).
     - `overview`: Synchronized 15-minute overview and Spark detail timeline, URL selection state, responsive navigation, and disconnect/expiry presentation (`src/overview/**`).
     - `measurement`: Offline matched-trial comparison CLI (`cendele measure compare`), resource target checks, and physical-hardware collection procedure (`src/measurement/**`, `tests/hardware/**`).
     - `engineering`: Repository conventions, single-role Blood build staging, deterministic/live verification harnesses, and the documentation checker (`workspace.blood`, `.dockerignore`, `scripts/*.py`, `scripts/docs/**`, `tests/support/**`, `tests/blood/**`).
   - **Recommended answer:** Split into focused one-behavior topics while retaining existing primary filenames where they match:
     - `access`: `hub.md` (Hub volume, local issuer, TLS, certificate renewal & reload) + `sessions.md` (HTTP dispatch, origin/CSRF, sign-in, rate limits, sessions)
     - `registration`: `pairing.md` (pairing codes, TLS fingerprint verification, credentials, rotation) + `reporting.md` (agent sessions, sampling loop, observation admission, backoff) + `contracts.md` (shared wire types, Blood hooks, `snapshot.js` polling & `window.cendele`)
     - `hardware`: `readings.md` (bounded Linux/PSI/thermal probes & unified memory) + `gpu.md` (DGX Spark `RM_USER_SHARED_DATA` vs NVML selection, freshness, fallback) + `network.md` (Ethernet/RDMA counters, rates, panel display)
     - `history`: `window.md` (monotonic receipt-time anchoring, 900 s retention, eviction, fixed `wall_epoch`, `history_revise`) + `snapshot.md` (`GET /api/v1/snapshot` cursor pagination, 4 MiB / 16 MiB caps, browser cache) + `freshness.md` (missing/stale/offline thresholds, per-series keys, SSR hooks)
     - `discovery`: `models.md` (local allowlist, `/metrics` & `/v1/models` scraping, generations, redaction, panel) + `peers.md` (interface addresses, netlink sockets, `/proc` worker probe)
     - `inference`: `performance.md` (rates, queues, cache, 60 s P95 histogram interpolation, eligible totals, snapshot schema) + `panel.md` (browser cards, sparklines, stale/insufficient/gap display)
     - `membership`: `matching.md` (corroboration, 3-tick streaks, competing overlap, eligibility) + `review.md` (overview panel, `/matches` UI, HTTP confirm/dismiss, 409 conflicts, SQLite persistence)
     - `overview`: `timeline.md` (single topic)
     - `measurement`: `comparison.md` (single topic; `tests/hardware/protocol.md` trimmed to operator collection steps only)
     - `engineering`: `README.md` only

2. **Decision-record bar and ADR numbering base (Criterion 4)**
   - **Question:** Which of the 11 unrecorded choices discovered in the audit should become new ADRs vs fold into existing ADRs, and should new ADRs use the conversion recipe's `base = 100` disjoint 100-number blocks (`0200`–`1199`) or compact sequential ranges starting at `0012`?
   - **Recommended answer:**
     - Create new ADRs for independent architectural choices:
       - `engineering`: Blood `0.0.24` + C FFI + server-rendered HTML/SVG/local JS stack; single-role temporary-workspace `feature.json` staging with compile-time `CENDELE_TESTING`.
       - `access`: `MALLOC_MMAP_THRESHOLD_=1048576` in the Hub container to isolate 32 MiB scrypt allocations from glibc heap retention.
       - `registration`: Re-encoding admitted `Observation` payloads to drop unknown fields, and 1 Hz shared HTTP polling (`snapshot.js`) + roster-change full-page reload (`roster.js`) over SSE/WebSockets.
       - `history`: Binding `wall_epoch` once at boot and bounding snapshot memory via 4 MiB cursor pages, 16 MiB queued cap (`503 Retry-After: 1`), and stripping `engine.buckets` from plotted points while retaining 60 raw observations in `source`.
       - `discovery`: Subordinating `/v1/models` aliases to `/metrics` `model_name` with heuristic redaction, and shedding histogram buckets before dropping services under the 40 KiB `Observation.services` cap.
       - `inference`: Withholding `+Inf`/non-cumulative P95, capping counters/sums at `2^53 - 1`, and withholding overlapping `"service"`/numbered-engine sums plus null cluster totals without `@membership`.
       - `membership`: Singleton JSON `membership` column in `/data/hub.db` (`user_version` 1→2, fail-closed) with volatile sockets/streaks, optimistic revision-hash `409` concurrency, and the `"@membership"` sentinel.
       - `overview`: Surfacing the first eligible service's first engine for overview P95/cache and the single busiest network port on collapsed Spark cards.
     - Fold tight sub-rules into existing governing ADRs: GB10 timestamp-advance / 1.5 s monotonic expiry into `0011-spark-driver-telemetry.md`, ACPI `device/path` thermal suffix matching into `0004-optional-hardware-probes.md`, and preserving `status == "matched"` on resource target misses into `0009-paired-overhead-evidence.md`.
     - Any new ADR whose original rationale is absent from `plans/spark-monitoring/` ends with `The reason for this choice was not recorded.` and is listed in the close-out Proof Bundle for user review.
     - Use **`base = 100`** per the conversion recipe (`0200`–`0299` through `1100`–`1199` for tickets `T02`–`T11`) so parallel capability branches never collide on ADR numbers.

3. **Shared `Surface` ownership and internal Blood hooks (Criteria 2 & 3)**
   - **Question:** Should shared HTTP routes (`GET /`, `GET /sparks/{agentId}`, `GET /api/v1/snapshot`) appear once in their route-owning capability's `## Surface` table with other capabilities linking there, and should internal Blood hooks stay in topics instead of `## Surface`?
   - **Recommended answer:** Yes. Every external entry point (HTTP route, CLI command, browser event/API, config file, installer script) appears once in its route-owning capability's `## Surface` table (`Entry point | Authorization | Side effects | Response`). Capabilities with no standalone external entry point (`hardware`, `inference`) state so in `## Surface` and link the owning capabilities (`access`, `registration`, `overview`). Internal Blood extension hooks (`src/access/registry.blood`, `src/registration/registry.blood`, `feature.json`) live in `registration/contracts.md` and each capability's `## Where to change it`.

4. **Product contract claims exceeding current test proof (Criterion 9)**
   - **Question:** Where an existing product contract (`stories/*.md`) or `Outcomes to preserve` claims more than the current tests prove (such as `"No listener on the Spark"`, physical co-location in `PAIR-01`, mid-run wall-clock jumps in `history`, slow-tab recovery / rendered stale age / post-reconnect gap in `LIVE-01`/`LIVE-02`, rendered uncertainty basis text and live dismissal in `GROUP-01`, or distinct unavailability reasons in `RATE-01`), should we tighten the contracts to match exactly what code and tests prove today and log every coverage gap for `/triage`?
   - **Recommended answer:** Yes. Tighten each contract's `ACn` criteria and `Outcomes to preserve` rows to state exactly what the code does and what the named existing tests prove (cross-linking `VIEW-01`/`RATE-01` where they prove cross-capability outcomes), and record every missing automated/live test check in `plans/documentation-findings/investigation.md` for `/triage`.

5. **Configuration, double-mapped support path, glossary vocabulary, and existing plan fate (Criteria 7 & 12)**
   - **Question:** Confirm these repository-specific values:
     - `docs/knowledge-base.json`: set `"source_areas": ["src/*", "deploy/*", "scripts/*.py"]` and `"story_citation_patterns": ["STORY:([A-Z]+-[0-9]{2})", "test \"([A-Z]+-[0-9]{2})\\b"]` (after consolidation).
     - `docs/specification/implementation.md`: map `tests/support/**` solely to `Engineering` (removing the duplicate `tests/support/agents.py` entry on the `Registration` row).
     - `GLOSSARY.md`: reformat all 20 non-Monitoring terms to the standard three-line form (`**Term**:`, definition, `_Avoid_: <word (sense)>`), and add `Dismissed match` and `Serving Spark` (avoiding `head` in user-facing text).
     - `plans/spark-monitoring/`: keep intact under `plans/` (already in `history_homes`; all 9 code tickets are merged on `dev` and only human-gated physical hardware acceptance and Gate 3 remain open).
     - Cross-repository links: keep the existing pinned commits in `docs/specification/references.md` and `docs/adr/0011-spark-driver-telemetry.md`.
   - **Recommended answer:** Adopt all five values above.

## Exploration & Evidence

### Audit report

Automated checks:
- `python scripts/docs/check_knowledge_base.py --format json`: exit `0` (`0` findings across `74` Markdown files, checker version `1.0.0`).
- `KB-DRIFT`: none (vendored `scripts/docs/check_knowledge_base.py` matches master SHA-256 `0080abf31f9b0b6f47d47e6d19ae4db2e259957500f73790d62759e8847ba744` after CRLF→LF normalization).

Reading-criteria findings (grouped by area; every `path:line` verified against the repository):

| Rule ID or criterion | `path:line` | Evidence | Fix class |
|---|---|---|---|
| Criterion 7 | `docs/knowledge-base.json:4` | `"source_areas": ["src/*"]` omits `"deploy/*"` and `"scripts/*.py"`, leaving `deploy/hub`, `deploy/agent`, and `scripts/*.py` unenforced by `KB-MAP` while `scripts/docs/` stays excluded as a source folder. | `one-outcome` |
| Criterion 7 | `docs/knowledge-base.json:6` | `"story_citation_patterns"` misses the five bare `test "HOST-01 ..."` citations in `tests/blood/hardware/agent/hardware_tests.blood:3,14,32,47,64`. | `one-outcome` |
| Criterion 2, Criterion 7 | `docs/specification/implementation.md:10` | `tests/support/agents.py` is mapped twice: under `Engineering` (`tests/support/**`, line 10) and under `Registration` (`tests/support/agents.py`, line 12). | `needs-decision` |
| Criterion 1 | `docs/REPO_NAVIGATION_MAP.md:7` | Capability rows on lines 7, 11–16, and 18 omit `tests/blood/<capability>/**/*.blood` unit test suites from their `Tests` column. | `one-outcome` |
| Criterion 12 | `GLOSSARY.md:40` | All 17 terms on lines 40–98 (`### Access` through `### Overview`) omit the trailing colon (`**Term**:`) and required `_Avoid_:` third line; `### Measurement` (lines 100–102) packs three terms into one prose paragraph. | `needs-decision` |
| Criterion 6, Criterion 12 | `docs/specification/access/README.md:2` | Missing scope line and `GLOSSARY.md` link after breadcrumb; `Where to change it` (line 14), `Source and verification` (line 18), and `Outcomes to preserve` (line 22) are prose instead of required tables and omit files/tests; `Surface` (line 26) uses `Entry \| Result`, merges distinct routes, omits `GET /logout` `405`, and overstates `GET /assets/{file}` (`.css`/`.js` only); `Topics` (lines 41–42) omits summary and lists `stories/hub.md`. | `one-outcome` |
| Criterion 2 | `docs/specification/access/hub.md:1` | Mixes multi-role Dockerfile/glibc allocator config, Hub trust/certificate lifecycle, and HTTP browser sessions in one topic. | `needs-decision` |
| Criterion 4 | `docs/specification/access/hub.md:8` | `MALLOC_MMAP_THRESHOLD_=1048576` in `deploy/hub/Dockerfile:83` has no ADR in `docs/adr/`. | `needs-decision` |
| Criterion 1, Criterion 2, Criterion 12 | `docs/specification/access/hub.md:6` | Duplicates agent driver-header and measurement CLI facts (line 6) and imperative measurement instructions (line 8); omits empty-`/data` `flock`, initial `active.pem`, full paths, and limits (line 12); misstates expired-`active.pem` `503` behavior and `hub_reload` exit `1` (lines 13–14); misstates `Cache-Control: no-store` as protected-only when `https.c:54-57` sets it on all responses (line 19); misstates unauthenticated `GET` redirect and `POST` `401` scope (line 20). | `one-outcome` |
| Criterion 9, Criterion 12 | `docs/specification/access/stories/hub.md:2` | Missing contract breadcrumb (line 2), missing `**Story.**` prefixes (lines 11, 19), missing `- **ACn:** Given/when/then` form (lines 13–15, 21–23), omits 12 h session expiry, corrupt-storage startup refusal, and 30-day/overdue automatic renewal proved by `HUB-01`/`HUB-02`, and `Test contract` (line 27) uses `Story \| Automated \| Browser` instead of per-AC `Story \| Criterion \| Test`. | `one-outcome` |
| Criterion 1, Criterion 4 | `docs/adr/0001-local-hub-trust.md:5` | `Governs` omits `src/access/native/https.c`, `src/access/package.blood`, `src/access/native/state.c`, `src/access/dashboard.blood`, `src/access/main.blood`, and `deploy/hub/Dockerfile`. | `one-outcome` |
| Criterion 1, Criterion 3, Criterion 6, Criterion 12 | `docs/specification/registration/README.md:2` | Missing scope line/glossary link (line 2); unlinked `How it behaves` (line 10); prose `Where to change it`/`Source and verification` omitting assets/FFI/manifest/tests (lines 14, 18); `Surface` (line 26) uses `Entry \| Result`, merges `GET`/`POST /sparks/new`, and omits `window.cendele` and `deploy/agent/install.sh`; `Topics` (lines 45–46) omits summary and lists `stories/pairing.md`. | `one-outcome` |
| Criterion 9, Criterion 12 | `docs/specification/registration/README.md:22` | `Outcomes to preserve` is prose without proving tests, and `"No listener on the Spark."` has no automated test in `tests/`. | `needs-decision` |
| Criterion 2 | `docs/specification/registration/pairing.md:6` | Combines registration/credentials, observation admission/backoff, and shared cross-capability contracts/browser polling in one topic. | `needs-decision` |
| Criterion 4 | `docs/specification/registration/pairing.md:15` | No ADR explains stripping unknown fields via re-encoding (`ingest.blood:45`) or 1 Hz HTTP polling (`snapshot.js`) + full-page reload on roster change (`roster.js:8`). | `needs-decision` |
| Criterion 1, Criterion 2, Criterion 6, Criterion 12 | `docs/specification/registration/pairing.md:4` | Missing scope-first opener (line 4); imprecise name filter/missing status codes (line 8); attributes TLS checks solely to `main.blood` instead of `agent_https.c` (line 9); omits deadlines/tick-sequence continuity (line 14); falsely claims `contracts.blood` validates all field ranges when `engine.cache`, `bucket.upper_seconds`, and `memory_available` without `memory_total` are unchecked (line 15); omits stale-tick `409`, `5xx`/`429`/`-1` backoff, and `401` exit `1` (line 16); cites phantom symbol `SeriesKey` (line 21); omits `missing_seconds` and `initial_reading` (lines 22–23); misattributes `roster.js` reload to `snapshot.js` and duplicates disconnect handling (line 24). | `one-outcome` |
| Criterion 6, Criterion 9, Criterion 12 | `docs/specification/registration/stories/pairing.md:3` | Missing contract breadcrumb/scope line (line 3), missing `**Story.**` (line 11), missing `- **ACn:**` form (lines 13–16), `Test contract` lacks per-AC test names and Blood tests (line 20), and line 13 claims co-located Hub host beyond containerized test proof while omitting proved behaviors (cancel code, restart retention, live update, wrong-issuer rejection, race contention, rate limiting). | `needs-decision` |
| Criterion 4 | `docs/adr/0002-agent-identity.md:5` | `Governs` omits `src/registration/pairing.blood`, `hub_registration.c`, `agent_https.c`, `agent_state.c`, and `deploy/agent/install.sh`. | `one-outcome` |
| Criterion 1, Criterion 3, Criterion 6, Criterion 9, Criterion 12 | `docs/specification/hardware/README.md:2` | Missing scope line/glossary link (line 2); unlinked `How it behaves` omitting `memory_total` (line 10); prose `Where to change it`/`Source and verification`/`Outcomes to preserve` (lines 14, 18, 22); `Surface` (line 26) uses `Entry \| Result` and lists internal hooks/other capabilities' screens instead of stating Hardware has no entry point of its own; `Topics` (lines 39–40) omits summary and lists `stories/readings.md`. | `one-outcome` |
| Criterion 2 | `docs/specification/hardware/readings.md:1` | Combines bounded Linux/PSI/thermal probes, GB10/NVML GPU selection, and Ethernet/RDMA network counters/display in one topic. | `needs-decision` |
| Criterion 4 | `docs/specification/hardware/readings.md:16` | Unrecorded decisions: GB10 timestamp-advance / 1.5 s monotonic expiry (`gb10.c:102-110`) and ACPI `device/path` thermal suffix selection (`linux.c:30-45`). | `needs-decision` |
| Criterion 1, Criterion 2, Criterion 6, Criterion 12 | `docs/specification/hardware/readings.md:4` | Missing scope-first opener and link to ADR `0011` (line 4); omits paths/symbols/limits and numbered GPU flow (lines 8–16); falsely claims Ethernet retains `link` state when `linux.c:55-62` and `network.blood:44-49` set `link` only for RDMA (line 20); omits `ifindex` reset and rate/label caps (line 21); misattributes MiB/s formatting to `panel.blood` instead of `hardware.js` and `snapshot.js` (line 22); duplicates Overview's expandable-section layout (line 24). | `one-outcome` |
| Criterion 6, Criterion 9, Criterion 12 | `docs/specification/hardware/stories/readings.md:2` | Missing breadcrumb/scope line (line 2), missing `**Story.**` and `- **ACn:**` form (lines 11–15), omits proved GPU expiry/recovery, `TGPU` fallback, RDMA link state/`<0.01 MiB/s`, and zero-vs-gap ACs, and `Test contract` (line 19) lacks per-AC test names and Blood tests. | `one-outcome` |
| Criterion 1, Criterion 4 | `docs/adr/0004-optional-hardware-probes.md:5` | `0004` `Governs` omits `native/{hardware.c,hardware.h,linux.c,nvml.c}`, `panel.blood`, and `hardware.js`; `0011` (`docs/adr/0011-spark-driver-telemetry.md:5`) omits `native/nvml.c` and `scripts/build.py`. | `one-outcome` |
| Criterion 1, Criterion 6, Criterion 12 | `docs/specification/history/README.md:2` | Missing scope line/glossary link (line 2); unlinked `How it behaves` (line 10); prose `Where to change it`/`Source and verification`/`Outcomes to preserve` omitting 5 source files and tests (lines 14, 18, 22); `Surface` uses `Entry \| Result` (line 26); `Topics` omits summary and lists `stories/window.md` (lines 39–40). | `one-outcome` |
| Criterion 2, Criterion 3, Criterion 9 | `docs/specification/history/README.md:22` | `Outcomes to preserve` clock-jump claim exceeds test proof (line 22); `Surface` duplicates `GET /api/v1/snapshot` across four capabilities and mixes internal Blood hooks (`report_admitted`, `snapshot_view`) with external APIs while omitting `window.cendele.history` methods (lines 28–31). | `needs-decision` |
| Criterion 2 | `docs/specification/history/window.md:6` | Bundles monotonic window/retention, cursor pagination/16 MiB cap, freshness/SSR hooks, browser cache, and `history_revise` in one topic. | `needs-decision` |
| Criterion 1, Criterion 2, Criterion 6, Criterion 12 | `docs/specification/history/window.md:4` | Missing scope-first opener (line 4); inaccurately describes `anchor_time` as computing multi-tick offsets when any non-consecutive tick re-anchors (`window.blood:55-60`, line 8); embeds `wall_epoch` ADR rationale inline and restates `access` clock behavior (line 9); misattributes `history_eligible` ownership and omits bucket stripping / 60-sample `source` cap (line 10); omits `more`, cursor format, 4 MiB/8 MiB caps, `Retry-After: 1`, `memory_status`, `"missing"` status, and duplicates `snapshot.js` disconnect handling (lines 14–20). | `one-outcome` |
| Criterion 6, Criterion 9, Criterion 12 | `docs/specification/history/stories/window.md:1` | Missing breadcrumb/scope line, `**Story.**`, `- **ACn:**` form, and per-AC `Test contract` (lines 1–30); three AC claims (`slow tab can recover`, rendered stale age `"N s ago"`, post-reconnect gap check at lines 14, 21, 23) exceed what `LIVE-01`/`LIVE-02` tests prove. | `needs-decision` |
| Criterion 4 | `docs/adr/0003-receipt-time-window.md:3` | `Governs` (line 5) omits `native/history.c`, `snapshot.blood`, `feature.json`, `history.ffi`; no ADR explains fixed boot `wall_epoch`, 4 MiB/16 MiB snapshot memory bounds, or stripping plotted `engine.buckets` while keeping 60 raw `source` samples. | `needs-decision` |
| Criterion 1, Criterion 3, Criterion 6, Criterion 9, Criterion 12 | `docs/specification/discovery/README.md:2` | Missing scope line/glossary link (line 2); `How it behaves` (line 10) is unlinked and misstates single cached worker path check (`peers.c:46,205-230`); `Where to change it` (line 14) misattributes model filtering to `metrics.blood` instead of `inventory.blood` and omits assets/FFI/manifest; `Source and verification`/`Outcomes to preserve` are prose without tests (lines 18, 22); `Surface` uses `Entry \| Result` and omits assets/panel routes/events (line 26); `Topics` omits summary and lists `stories/models.md` (lines 40–41). | `one-outcome` |
| Criterion 2 | `docs/specification/discovery/models.md:14` | Bundles netlink/proc coordination-peer diagnostics (`peers.c`) into `# Local models and metrics` alongside local HTTP scraping and inventory tracking. | `needs-decision` |
| Criterion 1, Criterion 2, Criterion 6, Criterion 12 | `docs/specification/discovery/models.md:4` | Missing scope-first opener and ADR `0010` link (line 4); imperative style omitting types/paths/limits/Hub panel states (lines 8–24); misstates test-image libcurl linkage and OpenSSL dynamic linking and duplicates `0010`/`engineering` (line 12); unnumbered `Check participants` misstating wildcard listener checks (line 16); omits unseen-binding 1/2/4 backoff (line 22) and missed-tick generation rotation (line 23); duplicates `ServiceEvidence` wire rules (line 24). | `one-outcome` |
| Criterion 6, Criterion 9, Criterion 12 | `docs/specification/discovery/stories/models.md:3` | Missing breadcrumb/scope line (line 3), missing `**Story.**` and `- **ACn:**` form (lines 11–15), line 15 overstates separate-machine request check beyond loopback redirect/binding tests, and `Test contract` (line 19) lacks per-AC test names and Blood tests. | `one-outcome` |
| Criterion 1, Criterion 4, Criterion 12 | `docs/adr/0005-bounded-local-discovery.md:5` | `0005` has two body paragraphs (lines 3 and 5) and omits `native/discovery.c` and `discovery.h` in `Governs` (line 7); `0010` (`docs/adr/0010-agent-http-dependencies.md:5`) omits `native/discovery.c`, `registration/package.blood`, and `agent_https.c`. | `one-outcome` |
| Criterion 4 | `src/discovery/inventory.blood:28` | No ADR explains `/v1/models` subordination + heuristic `display_name()` redaction (`inventory.blood:28-62`) or 40 KiB `Observation.services` bucket shedding (`src/discovery/local.blood:133-143`). | `needs-decision` |
| Criterion 1, Criterion 2, Criterion 3, Criterion 6, Criterion 9, Criterion 12 | `docs/specification/inference/README.md:2` | Missing scope line/glossary link (line 2); unlinked `How it behaves` (line 10); prose `Where to change it`/`Source and verification`/`Outcomes to preserve` omitting `inference.js`/`inference.css`/`feature.json` and tests (lines 14, 18, 22); `Surface` uses `Entry \| Result`, collapses `/` and `/sparks/{id}` into `Dashboard`, and misattributes overview service-count coverage to inference (lines 26–29); `Topics` omits summary and lists `stories/performance.md` (lines 37–38). | `one-outcome` |
| Criterion 1, Criterion 6, Criterion 12 | `docs/specification/inference/performance.md:4` | Missing scope-first opener (line 4); imperative style omitting paths/types/limits (`2^53 - 1`, `buckets.len() >= 2`, `< 1000 ms` live cutoff, line 8); omits `"service"` vs engine overlap withholding, conflict clearing, and `available == false` behavior (line 9); conflates `first_count` and `p95_ms` `compatible_buckets` prerequisites (line 14). | `one-outcome` |
| Criterion 1, Criterion 2 | `src/inference/assets/inference.js:1` | Inference browser panel behavior (`panel.blood`, `inference.js`, `inference.css`) is undocumented on any specification page. | `needs-decision` |
| Criterion 1, Criterion 6, Criterion 9, Criterion 12 | `docs/specification/inference/stories/performance.md:3` | Missing breadcrumb/scope line, `**Story.**`, `- **ACn:**` form, and per-AC `Test contract` (lines 3–21); line 15 claims distinct unavailability reasons (`too few observations, a reset or a gap`) not produced by code or asserted by `RATE-01` tests. | `needs-decision` |
| Criterion 4 | `docs/adr/0007-service-counter-identity.md:5` | `Governs` omits `src/inference/assets/inference.js` and `src/inference/panel.blood`; no ADR records `+Inf`/non-cumulative P95 withholding (`histogram.blood:36`), `2^53 - 1` counter caps (`series.blood:99`), or `"service"`/engine overlap and null-without-`@membership` totals (`series.blood:125,219`). | `needs-decision` |
| Criterion 1, Criterion 3, Criterion 6, Criterion 9, Criterion 12 | `docs/specification/membership/README.md:2` | Missing scope line/glossary link (line 2); unlinked `How it behaves` omitting `reviewable: false` cases (line 10); prose `Where to change it`/`Source and verification`/`Outcomes to preserve` omitting C/JS/CSS/FFI/manifest and tests (lines 14, 18, 22); `Surface` uses `Entry \| Result`, omits HTTP method on `/matches` and `#membership` overview panel, and falsely lists `coverage` in snapshot output (lines 26–31); `Topics` omits summary and lists `stories/review.md` (lines 39–40). | `one-outcome` |
| Criterion 2 | `docs/specification/membership/review.md:6` | Bundles corroboration/matching, administrator review, snapshot/HTTP API, and SQLite choice storage into one topic and repeats `409` rules. | `needs-decision` |
| Criterion 1, Criterion 6, Criterion 12 | `docs/specification/membership/review.md:4` | Missing scope-first opener, paths/types/limits, and declarative style (lines 1–28); refers to `"registered interface addresses"` instead of reported `Observation.addresses` (line 8); omits streak digest/continuity and same-head multi-endpoint competition (line 9); conflates IDs and omits same-slot `history_revise` and `state.pending` (line 10); omits overview `#membership` panel and `independent` filtering (line 14); omits non-revision `409` cases, `retain_choice` stale downgrade, per-point vs top-level filtering, exact `basis` wire strings, HTTP auth/CSRF/`503` limits, and shared `/data/hub.db` startup validation rules (lines 15–28). | `one-outcome` |
| Criterion 5, Criterion 6, Criterion 9, Criterion 12 | `docs/specification/membership/stories/review.md:3` | Missing breadcrumb/scope line, `**Story.**`, `- **ACn:**` form, and per-AC `Test contract` (lines 3–21); line 13 uses internal term `"head"` instead of `"Serving Spark"`; lines 11 and 14–15 claim behaviors not proved by `GROUP-01` tests (rendered uncertainty basis text, live dismissal, dismissed restart survival, cluster double-count check). | `needs-decision` |
| Criterion 1, Criterion 4 | `docs/adr/0006-membership-evidence.md:3` | Line 3 refers to `"registered interfaces"` and omits same-slot peer revision; `Governs` (line 5) omits `review.blood`, `native/membership.c`, and `assets/membership.js`; no ADR records singleton JSON choice persistence vs volatile sockets, optimistic revision-hash `409` concurrency, or the `"@membership"` sentinel. | `needs-decision` |
| Criterion 1, Criterion 2, Criterion 3, Criterion 6, Criterion 9, Criterion 12 | `docs/specification/overview/README.md:2` | Missing scope line/glossary link (line 2); overclaims browser/Spark live status owned by Registration/History (line 6); unlinked `How it behaves` (line 10); prose `Where to change it`/`Source and verification`/`Outcomes to preserve` omitting paths/tests (lines 14, 18, 22); `Surface` uses `Entry \| Result`, repeats routes owned by Access/Registration without linking, omits panel controls/assets, and calls the Hub slot `TICK` (lines 26–30); `Topics` omits summary and lists `stories/timeline.md` (lines 38–39). | `one-outcome` |
| Criterion 1, Criterion 2, Criterion 6, Criterion 12 | `docs/specification/overview/timeline.md:4` | Missing scope-first opener (line 4); imperative style omitting paths/symbols/limits/controls/ARIA/breakpoints/busiest-port summary (lines 8–10); omits `item.eligible` and trace identity keys and uses `BOOT.TICK` (line 9); duplicates `hardware/readings.md:24` (line 10); unnumbered `Respond to losses` misattributes and duplicates `snapshot.js` disconnect/reconnect behaviors (line 14). | `one-outcome` |
| Criterion 6, Criterion 9, Criterion 12 | `docs/specification/overview/stories/timeline.md:3` | Missing breadcrumb/scope line (line 3), missing `**Story.**` (line 11), missing `- **ACn:**` form and omits multiple user-visible behaviors proved by `VIEW-01` (lines 13–15), and `Test contract` (line 19) lacks per-AC test names. | `one-outcome` |
| Criterion 4 | `docs/adr/0008-shared-selection.md:5` | `Governs` omits `src/overview/details.blood`; no ADR records surfacing only `service.engines[0]` of the first eligible service and the single busiest port on collapsed overview cards (`src/overview/assets/timeline.js:136,273`). | `needs-decision` |
| Criterion 1, Criterion 3, Criterion 6, Criterion 9, Criterion 12 | `docs/specification/measurement/README.md:2` | Missing scope line/glossary link (line 2); unlinked `How it behaves` (line 10); prose `Where to change it`/`Source and verification`/`Outcomes to preserve` omitting `records.blood`, `resources.blood`, and tests (lines 14, 18, 20); `Surface` uses `Entry \| Result` and omits exclusive `0600` creation and exit codes (line 26); `Topics` omits summary and lists `stories/comparison.md` (lines 36–37). | `one-outcome` |
| Criterion 1, Criterion 2, Criterion 6, Criterion 12 | `docs/specification/measurement/comparison.md:4` | Missing scope-first opener, types/paths, numbered flow, and ADR `0009` link (line 4); omits strict CLI argument order, exit codes `0`/`1`/`2`, and exclusive `0600` creation (line 4); conflates exit-`2` rejections with exit-`0` assessment reasons (`invalid_elapsed_s`) and omits `missing_samples`, `invalid_missed`, cost/scope checks, JSON schemas, rate formulas, target scopes, minimum 3 pairs, `duplicate_half` null index, `changed_elapsed_s`, `idle-*` null deltas, and reason propagation (lines 8–32). | `one-outcome` |
| Criterion 1, Criterion 2, Criterion 6 | `tests/hardware/protocol.md:1` | Missing scope-first opener (line 1); duplicates CLI schema/matching/interpretation rules owned by `comparison.md` while defining rate formulas that belong in `comparison.md` (lines 10–25); misstates `elapsed_s` repetition matching, `placement` vs every Spark host for `empty_hub`, and inconclusive recovery when a failed pair remains in the file (lines 12–13, 25). | `one-outcome` |
| Criterion 6, Criterion 9, Criterion 12 | `docs/specification/measurement/stories/comparison.md:1` | Missing breadcrumb/scope line, `**Story.**`, `- **ACn:**` form, proved ACs (zero vs unknown, placement/scenario isolation, order/scope/duplicate/malformed-input checks), and per-AC `Test contract` with Blood tests (lines 1–22). | `one-outcome` |
| Criterion 4, Criterion 12 | `docs/adr/0009-paired-overhead-evidence.md:3` | Has two body paragraphs (lines 3 and 5) instead of one, omits `src/measurement/*.blood` in `Governs` (line 7), and no ADR records why resource target misses keep `status == "matched"` (`report.blood:95`). | `needs-decision` |
| Criterion 1 | `docs/specification/engineering/README.md:8` | `What it owns` omits build/staging scripts and verification harnesses mapped in `implementation.md:10` (line 8); `Conventions` misstates `feature.json` `shared` scope, Hub-only asset flattening, and `CENDELE_TESTING` injection condition (line 22). | `one-outcome` |
| Criterion 4 | `docs/specification/engineering/README.md:30` | States `No decision record governs this capability.` despite two foundational unrecorded decisions: pinned Blood `0.0.24` + C FFI + SSR HTML/SVG/local JS stack, and single-role temporary-workspace `feature.json` staging. | `needs-decision` |
| Criterion 1, Criterion 2 | `docs/agents/verify.md:9` | Omits Ubuntu `curl` source and NVIDIA `580.196.07` archive downloads and Chromium image use in `check.py`/Python fixtures (line 9); calls `live.py all` "every delivered browser journey" omitting offline CLI `COST-01` (line 15); places manual physical-host Spark and `ldd` checks (omitting `nvidia-COPYING`) under `Gate 1 deterministic checks reference` (lines 37, 39). | `one-outcome` |

Verdict: **not compliant**.

### Code that looks wrong

These 13 verified product/build defects must not be changed by `/document`; consolidation writes them into `plans/documentation-findings/investigation.md` for `/triage`:

1. `src/access/native/state.c:175` — `hub_open()` and write paths open `/data/hub.db` without `sqlite3_busy_timeout()` (0 ms default); concurrent `cendele hub renew` or `hub_registration.c:23` access can immediately fail with `SQLITE_BUSY`, causing exit `1` or HTTP `503`.
2. `src/registration/contracts.blood:125` — `valid_service` does not validate `engine.cache` (`0..1`), `bucket.upper_seconds` (finite `> 0`), or integer bounds (`<= 2^53 - 1`), so invalid values return HTTP `204` instead of `400`.
3. `src/registration/contracts.blood:138` — `valid_observation` checks `memory_available <= memory_total` only when `memory_total` is present and applies no `2^53 - 1` cap to memory fields, admitting arbitrary `u64` values with HTTP `204`.
4. `src/registration/main.blood:24-30,63` vs `src/registration/pairing.blood:17-23,53` — Agent accepts uppercase hex pairing codes while Hub accepts only lowercase hex, burning a rate-limit attempt with HTTP `401` on uppercase input.
5. `src/registration/roster.blood:103` vs `src/registration/main.blood:39-42` — `show_pairing_code` renders `https://$host` without forcing `:PORT`, but `hub_url` rejects bare hosts without `:PORT` (exit `2`) when accessed on default port `443`.
6. `src/registration/roster.blood:115-122` vs `src/registration/assets/snapshot.js:29` — SSR `memory_reading` rounds nonzero values `< 0.005 GiB` to `"0 GiB"`, whereas client `seriesValue` renders `"<0.01 GiB"`.
7. `src/history/native/history.c:61,92` — `pending` uses `id TEXT PRIMARY KEY` with `INSERT OR REPLACE`; a re-anchored report arriving before a held `slot = now + 1` point promotes overwrites and silently drops the future point, leaving a false gap.
8. `src/discovery/metrics.blood:102-105,162` — Conflicting `vllm:time_to_first_token_seconds_count` series set `bad_buckets` (clearing buckets) instead of `conflict` (dropping engine), letting an inconsistent `first_count` survive.
9. `src/discovery/native/peers.c:100-109,127-131` — `shared_listener` filters by `b->family == family`, so a Linux dual-stack `[::]:port` wildcard listener does not deduplicate an `AF_INET` binding on the same port.
10. `src/membership/decisions.blood:97-110,119-131` — `retain_choice` and `apply_choices` force any saved choice (confirmed or dismissed) with an offline/unreported/evicted worker into `unresolved` / `basis: "stale"` / `eligible: false` / `reviewable: false` indefinitely until the generation or model changes.
11. `src/membership/decisions.blood:155-169` — `admit_membership` evaluates `retain_choice` against `visible` (which promotes jitter-held future `pending` points early) and immediately deletes invalidated saved choices from live state and SQLite up to one second early.
12. `src/overview/assets/timeline.js:28-30,201-205,333-335` (and lines `269,278-282`; `src/overview/page.blood:14`) — `.memory-history svg` selection marker uses `xPosition(selected)` over `[oldest, now]` while `history.js:62-68` plots on fixed 900 s (`899 + slot - now`), misaligning the marker during the first 15 minutes; `.port-summary` shows `"Gap"` while offline when hardware shows `"Offline"`; first-load disconnect leaves `#view-time` as `"Connecting…"` without firing `cendele:disconnected`.
13. `src/measurement/report.blood:67-71,105-115` and `src/measurement/main.blood:45-51` — Missing order-1 baseline triggers spurious `"invalid_order"`; dropping one half of a middle pair breaks alternation tracking (`"non_alternating_order"`); failed `write_all` leaves a partial `.CreateNew` output file behind.
14. `scripts/build.py:174-177`, `deploy/hub/Dockerfile:5,70,79`, and `scripts/harness.py:65-67` — `build.py` copies `/driver/COPYING` without checking existence; `Dockerfile` installs unused `libjson-c-dev`/`libjson-c5`; `harness.py` builds the Hub image even for standalone `COST-01` runs.

### Inventory

#### Markdown files and lines per folder

| Folder | Files | Lines |
|---|---:|---:|
| `.` (`AGENTS.md`, `CLAUDE.md`, `GLOSSARY.md`, `README.md`) | 4 | 229 |
| `docs` | 3 | 81 |
| `docs/adr` | 12 | 100 |
| `docs/agents` | 4 | 77 |
| `docs/specification` | 4 | 76 |
| `docs/specification/access` | 2 | 62 |
| `docs/specification/access/stories` | 1 | 30 |
| `docs/specification/discovery` | 2 | 65 |
| `docs/specification/discovery/stories` | 1 | 21 |
| `docs/specification/engineering` | 1 | 30 |
| `docs/specification/hardware` | 2 | 64 |
| `docs/specification/hardware/stories` | 1 | 21 |
| `docs/specification/history` | 2 | 60 |
| `docs/specification/history/stories` | 1 | 30 |
| `docs/specification/inference` | 2 | 58 |
| `docs/specification/inference/stories` | 1 | 21 |
| `docs/specification/measurement` | 2 | 69 |
| `docs/specification/measurement/stories` | 1 | 22 |
| `docs/specification/membership` | 2 | 68 |
| `docs/specification/membership/stories` | 1 | 21 |
| `docs/specification/overview` | 2 | 53 |
| `docs/specification/overview/stories` | 1 | 21 |
| `docs/specification/registration` | 2 | 70 |
| `docs/specification/registration/stories` | 1 | 22 |
| `plans/spark-monitoring` | 9 | 738 |
| `plans/spark-monitoring/issues` | 9 | 338 |
| `tests/hardware` | 1 | 25 |
| **Total** | **74** | **2,472** |

#### Contradictions with the code

Every capability has concrete divergences from source/config/tests (details in the audit table above):
- `access`: `Cache-Control: no-store` scope, unauthenticated `GET`/`POST` routing, expired `active.pem` `503` and `hub_reload` exit `1`, `GET /assets/{file}` extension restriction, `GET /logout` `405`.
- `registration`: phantom `SeriesKey` symbol, unchecked `engine.cache`/`bucket.upper_seconds`/`memory_available` ranges in `contracts.blood`, stale-tick `409` and `401` exit `1`, `roster.js` reload ownership.
- `hardware`: Ethernet `link` state non-existence, `panel.blood` vs `hardware.js`/`snapshot.js` formatting ownership, missing `memory_total` mention.
- `history`: `anchor_time` non-consecutive re-anchoring, `history_eligible` ownership, missing `more`/`memory_status`/`"missing"` status and `Retry-After: 1`.
- `discovery`: single cached worker path check, `inventory.blood` vs `metrics.blood` ownership, test-image static libcurl linkage and dynamic OpenSSL, unseen-binding 1/2/4 backoff, missed-tick generation rotation, wildcard listener trigger condition.
- `inference`: `first_count` vs `p95_ms` `compatible_buckets` prerequisite, undocumented `inference.js` panel, non-existent unavailability reason distinctions in `RATE-01` story, overview vs inference coverage attribution.
- `membership`: `reviewable: false` cases, `Observation.addresses` vs `"registered interfaces"`, `retain_choice` stale downgrade, non-revision `409` cases, per-point vs snapshot filtering, `coverage` field non-existence.
- `overview`: `BOOT.TICK` vs Hub slot naming, browser/Spark live status ownership, `timeline.js` vs `snapshot.js` disconnect handling.
- `measurement`: exit-`2` vs exit-`0` `invalid_elapsed_s`, missing cost/scope/group rules, `tests/hardware/protocol.md` `elapsed_s`/placement/inconclusive mismatches.
- `engineering`: `feature.json` `shared` scope, Hub-only asset flattening, `CENDELE_TESTING` condition, `verify.md` downloads/Chromium usage/`live.py all`/`nvidia-COPYING`/manual checks under Gate 1.

#### Temporal passages

Zero `KB-HISTORY` phrase/date/ticket-key violations and zero TODO/TBD/legacy/unbuilt-work passages appear outside `history_homes`. Historical delivery records reside in `plans/spark-monitoring/` (under `plans/**`).

#### Decision candidates

Eleven unrecorded decisions identified across `engineering` (2), `access` (1), `registration` (1), `hardware` (2), `history` (1), `discovery` (2), `inference` (3 bundled), `membership` (3 bundled), `overview` (1), and `measurement` (1), detailed under Open Decision 2.

#### Facts another repository owns

- `FeanorsCodeSL/feanors-dev-environment` (`docs/engineering/README.md`, pinned at `a79aa14fbe294948b84d703dd18c6946c802ae35` in `docs/specification/references.md:9`): shared engineering handbook rules; linked, not copied.
- `anomalyco/blood` (`v0.0.24`, linked in `docs/specification/references.md:10-11`): compiler release, FFI guide, security policy.
- OpenSSL 3.0 (`SSL_CTX_new`, linked in `docs/specification/references.md:11`).
- `NVIDIA/open-gpu-kernel-modules` (`580.196.07`, linked in `docs/adr/0011-spark-driver-telemetry.md:3`): shared telemetry header layout and unprivileged kernel permission rules.

## Out of scope

- Modifying product code (`src/**`, `deploy/**`, `scripts/*.py` other than vendored checker updates if needed) or tests (`tests/**` other than `tests/hardware/protocol.md`).
- Adding or modifying automated/live tests to cover newly discovered test-coverage gaps (logged in `plans/documentation-findings/investigation.md` for `/triage`).
- Running physical DGX Spark or TrueNAS acceptance trials tracked in `plans/spark-monitoring/proof.md`.
