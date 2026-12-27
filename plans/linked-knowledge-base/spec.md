# Cendelë · Linked knowledge base compliance

Destination specification for bringing Cendelë's documentation into full compliance with the [linked knowledge base standard](../../docs/DOCUMENTATION_GOVERNANCE.md). Background audit evidence and decision trade-offs live in [investigation.md](investigation.md).

## 1. Problem & Destination

### Problem

Although `python scripts/docs/check_knowledge_base.py` currently exits `0` (`0` findings across `74` Markdown files, `2,472` lines, with zero checker drift), the full reading-criteria audit returned **not compliant** across all ten capabilities and shared maps:

- **Inventory:** `74` Markdown files (`2,472` lines) — `4` root files (`229` lines), `3` `docs/` routers (`81` lines), `12` `docs/adr/` files (`100` lines), `4` `docs/agents/` pages (`77` lines), `32` `docs/specification/` pages (`761` lines), `1` `tests/hardware/protocol.md` (`25` lines), and `18` historical `plans/spark-monitoring/` files (`1,076` lines).
- **Structural & register gaps:** All nine domain capability `README.md` pages lack opening scope/glossary lines, required tables (`Where to change it`, `Source and verification`, `Outcomes to preserve` with proving tests, 4-column `Surface`), and topic summaries, and list `stories/*.md` under `## Topics`. All nine product contracts lack standard breadcrumbs, `**Story.**` prefixes, `- **ACn:** Given/when/then` criteria, and per-AC `## Test contract` tables. Twenty of twenty-six `GLOSSARY.md` terms lack the three-line `**Term**:` / definition / `_Avoid_:` form. Two ADRs (`0005`, `0009`) have two body paragraphs instead of one.
- **Code contradictions & duplication:** Every capability contains factual contradictions or omissions against `src/`, `deploy/`, `scripts/`, and `tests/` (including a phantom `SeriesKey` symbol, unchecked validation claims, wrong file ownership, missing routes/limits/status codes, and duplicated rules across capabilities and `tests/hardware/protocol.md`).
- **Scope, decision, and contract gaps:** Seven capabilities bundle multiple behaviors into one topic (and `inference` omits its browser panel); eleven architectural choices lack ADRs (including two foundational `engineering` decisions); six product-contract/outcome claims exceed current test proof; `docs/knowledge-base.json` omits `deploy/*`, `scripts/*.py`, and Blood test story citations; `tests/support/agents.py` is double-mapped in `implementation.md`; `REPO_NAVIGATION_MAP.md` omits `tests/blood/**`.
- **Temporal passages & external facts:** Zero `KB-HISTORY` violations exist outside `history_homes`; cross-repo facts are already linked via pinned revisions in `docs/specification/references.md` and `docs/adr/0011-spark-driver-telemetry.md`.

### Destination

- `python scripts/docs/check_knowledge_base.py` exits `0` with **no** temporary `excluded` entries and tightened `source_areas` and `story_citation_patterns`.
- All 12 reading criteria hold across every capability, topic, product contract, ADR, glossary entry, and navigation map.
- Zero legacy or duplicative documentation passages remain; every verified code defect and test-coverage gap is handed off to `plans/documentation-findings/investigation.md` for `/triage` with zero changes to product code or tests.

## 2. User Stories

### US-01 — Find anything from the entry point

**Story.** As a reader starting from `AGENTS.md`, I want to reach the answer to any operational, architectural, or verification question within three links, so that every answer I read matches the running code.

### US-02 — Every capability is documented accurately

**Story.** As a maintainer, I want each capability page and focused topic to state what it owns, how it behaves today, where to change it, how it is verified, which entry points it exposes, and which decisions govern it, so that no fact is duplicated or contradicted by the code.

### US-03 — Decisions keep their reasons

**Story.** As a maintainer, I want every architectural or behavioral decision that explains today's system to have a concise single-paragraph record linked from its capability, with any record lacking a documented rationale flagged for my review, so that I understand why the code works the way it does.

### US-04 — The documentation describes today

**Story.** As a reader, I want every page outside the history folders to describe present-tense system truth without outdated claims, phantom symbols, or unverified test promises, so that I can trust the documentation without cross-checking every source file.

### US-05 — The quality command catches broken documentation

**Story.** As a maintainer, I want the documentation checker and repository quality harness to cover all source areas (including deployment and scripts) and all story citations (including Blood unit tests), failing with exact file and line numbers when documentation breaks.

### US-06 — Product contracts I can confirm

**Story.** As the administrator, I want every user-facing feature to have a plain-language product contract whose acceptance criteria match exactly what the system does and name the existing automated and live tests that prove each criterion, so that I can confirm behavior without reading code.

### US-07 — Code and test gaps are reported, not changed

**Story.** As the repository owner, I want every code defect and missing test check uncovered during the documentation audit recorded in a triage-ready investigation without altering product code or tests, so that documentation work stays isolated and defects enter `/triage` cleanly.

## 3. Architectural & Behavioral Decisions

### Capability split and topic layout

Ten capabilities under `docs/specification/`, each owning disjoint source paths and focused one-behavior topics:

| Capability | Ownership line | Source paths | Topics |
|---|---|---|---|
| `access` | Private Hub state, local issuer, TLS renewal, administrator sign-in, session cookies, and the protected page shell | `src/access/**`, `deploy/hub/**` | `hub.md` (state, issuer, TLS renewal/reload), `sessions.md` (HTTP dispatch, origin/CSRF, sign-in, rate limits, sessions) |
| `registration` | One-time Spark pairing, permanent machine identities, native agent lifecycle, observation admission, shared wire/hook contracts, and browser snapshot polling | `src/registration/**`, `deploy/agent/**` | `pairing.md` (codes, TLS fingerprint check, credentials, rotation), `reporting.md` (sessions, sampling, admission, backoff), `contracts.md` (shared wire types, hooks, `snapshot.js` & `window.cendele`) |
| `hardware` | Bounded Linux memory/pressure/thermal probes, DGX Spark shared-driver vs NVML GPU selection, Ethernet/RDMA port rate calculation, and per-Spark hardware presentation | `src/hardware/**` | `readings.md` (bounded Linux/PSI/thermal probes & unified memory), `gpu.md` (GB10 `RM_USER_SHARED_DATA` vs NVML selection & freshness), `network.md` (Ethernet/RDMA counters, rates, panel) |
| `history` | Volatile 900-second Hub receipt-time window, cursor-paginated snapshots, contact/sensor freshness tracking, and the browser history cache | `src/history/**` | `window.md` (anchoring, 900 s retention, eviction, `wall_epoch`, `history_revise`), `snapshot.md` (cursor pagination, 4 MiB / 16 MiB caps, browser cache), `freshness.md` (missing/stale/offline thresholds, series keys, SSR hooks) |
| `discovery` | Local vLLM binding allowlist, `/metrics` and `/v1/models` scraping, service generations, safe model naming, and netlink/proc coordination-peer diagnostics | `src/discovery/**` | `models.md` (bindings, `/metrics` & `/v1/models`, generations, redaction, panel), `peers.md` (interface addresses, netlink sockets, `/proc` worker probe) |
| `inference` | Per-engine throughput, queue depth, KV cache occupancy, 60-second first-token P95 latency estimation, eligible cluster totals, and browser performance cards | `src/inference/**` | `performance.md` (rates, queues, cache, 60 s P95, totals, snapshot fields), `panel.md` (browser cards, sparklines, stale/insufficient/gap rendering) |
| `membership` | Corroborated worker grouping, 3-tick streaks, competing-head detection, administrator match review, and persisted match choices | `src/membership/**` | `matching.md` (corroboration, streaks, competition, eligibility), `review.md` (overview panel, `/matches` UI, confirm/dismiss HTTP API, SQLite persistence) |
| `overview` | Synchronized 15-minute overview and Spark detail timeline, URL selection state, responsive navigation, and disconnect/expiry presentation | `src/overview/**` | `timeline.md` (overview & Spark detail timeline, `?at=` selection, controls, breakpoints, gaps/expiry/disconnect) |
| `measurement` | Offline matched-trial comparison CLI (`cendele measure compare`), resource target checks, and physical-hardware collection procedure | `src/measurement/**`, `tests/hardware/**` | `comparison.md` (CLI contract, validation, formulas, targets, report schema; `tests/hardware/protocol.md` holds physical collection procedure only) |
| `engineering` | Repository conventions, single-role Blood build staging, deterministic/live verification harnesses, and the documentation checker | `workspace.blood`, `.dockerignore`, `scripts/*.py`, `scripts/docs/**`, `tests/support/**`, `tests/blood/**` | `README.md` only (reserved `engineering` capability) |

### Configuration (`docs/knowledge-base.json`)

- **Final values (set in `T12`):**
  - `"checker_version": "1.0.0"`
  - `"user_facing": true`
  - `"source_areas": ["src/*", "deploy/*", "scripts/*.py"]` (`scripts/docs/` excluded as a source folder per standard Criterion 7 and mapped to `engineering` in `implementation.md`)
  - `"test_roots": ["tests"]`
  - `"story_citation_patterns": ["STORY:([A-Z]+-[0-9]{2})", "test \"([A-Z]+-[0-9]{2})\\b"]`
  - `"external_state": []`
  - `"history_homes": ["docs/adr/**", "CHANGELOG.md", "plans/**"]`
  - `"excluded": []`
  - `"generated": []`
  - `"ticket_key_pattern": null`
- **Temporary `T01` values (removed in `T12`):** `"excluded": ["docs/adr/**", "docs/specification/*/stories/**"]` and `"story_citation_patterns": []`, enabling parallel capability tickets `T02`–`T11` to add ADRs and update product contracts without touching `docs/adr/README.md` or `docs/specification/stories.md`.

### Shared surface ownership, ADRs, contracts, glossary, and existing plans

- **Single-home `## Surface` tables:** Every external caller entry point (HTTP route, CLI command, browser page/control, browser event, `window.cendele` API, config file, installer script) appears once in its route-owning capability's 4-column `## Surface` table (`Entry point | Authorization | Side effects | Response`). `hardware` and `inference` state they expose no standalone entry point and link the capabilities that serve their panels and snapshot fields. Internal Blood hooks live in `registration/contracts.md` and each capability's `## Where to change it`.
- **ADR numbering base and scope:** Existing ADRs `0001`–`0011` stay in place and are updated to single-paragraph form with complete `Governs` lines (`0004`, `0009`, and `0011` also absorb tight sub-rules). New ADRs use `base = 100`, assigning each capability ticket `T02`–`T11` the disjoint block `base + (NN - 1) * 100` through `base + NN * 100 - 1` (`0200`–`0299` for `T02` through `1100`–`1199` for `T11`). Any new ADR whose rationale is not recorded in `plans/spark-monitoring/` ends with `The reason for this choice was not recorded.` and is listed in the close-out Proof Bundle.
- **Product contracts aligned with test proof:** Every `stories/*.md` contract uses the standard breadcrumb, opening scope sentence, `**Story.**` prefix, `- **ACn:** Given …, when …, then …` criteria matching proven code/test behavior, and a `Story | Criterion | Test` `## Test contract` naming exact proving tests. Unproved claims and missing test checks move to `plans/documentation-findings/investigation.md`.
- **Glossary (`GLOSSARY.md`):** All terms use the three-line format (`**Term**:`, definition, `_Avoid_: <word (sense)>`), adding `Dismissed match` and `Serving Spark` (avoiding `head` in user-facing text).
- **Existing plan (`plans/spark-monitoring/`):** Retained intact under `plans/` (`history_homes`), as all nine code slices are merged on `dev` and only human-gated physical hardware acceptance remains open.
- **Cross-repository links:** Keep pinned revisions in `docs/specification/references.md` (`feanors-dev-environment` `a79aa14fbe294948b84d703dd18c6946c802ae35`, Blood `v0.0.24`, OpenSSL 3.0) and `docs/adr/0011-spark-driver-telemetry.md` (NVIDIA `580.196.07`).

## 4. Story Verification Matrix

Every row requires `python scripts/docs/check_knowledge_base.py` to exit `0`.

| Story ID | Automated Tests (Happy Path + Edge Cases) | Live User-Perspective E2E Check |
|---|---|---|
| `US-01` | `python scripts/docs/check_knowledge_base.py` exits `0` with zero temporary exclusions; `T12` fresh-reader check answers all 10 fixed questions from `AGENTS.md` within three links and matches source code. | Exercise documented navigation and live Hub journeys (`python scripts/live.py HUB-01`, `VIEW-01`) per `docs/agents/verify.md`, confirming routes, labels, and artifacts match the reached docs. |
| `US-02` | `python scripts/docs/check_knowledge_base.py` exits `0`; every capability `README.md` has scope line, glossary link, and all required tables in order; every `NN-coverage.md` row is moved, linked, or dropped with zero duplicated facts; `implementation.md` maps each source path once. | Run capability-matching live checks from `docs/agents/verify.md` (`python scripts/live.py <ID>` per delivered story) and confirm observed live behavior matches each capability's topics and `Surface` table. |
| `US-03` | `python scripts/docs/check_knowledge_base.py` exits `0`; every ADR under `docs/adr/` is single-paragraph with a valid `Governs` line and linked once from `docs/adr/README.md` and once from its capability `README.md`; unknown-reason ADRs are listed in the Proof Bundle. | Confirm live behaviors governed by new/updated ADRs (e.g., `python scripts/live.py HUB-01`, `HOST-01`, `LIVE-01`, `FIND-01`, `GROUP-01`, `RATE-01`, `VIEW-01`, `COST-01`) match their recorded choices. |
| `US-04` | `python scripts/docs/check_knowledge_base.py` exits `0` with zero temporary exclusions (`KB-HISTORY` clean); grep confirms zero phantom symbols (`SeriesKey`), zero stale `BOOT.TICK` references, and zero contradictions from the audit table. | Verify live dashboard UI text (`python scripts/live.py LIVE-02`, `RATE-01`, `VIEW-01`) matches present-tense doc descriptions of stale/offline/gap/insufficient states. |
| `US-05` | `python scripts/docs/check_knowledge_base.py` exits `0`; `python scripts/check.py HUB-01` invokes the checker via `scripts/harness.py:56`; in a scratch copy, introducing a broken link, an unmapped file under `deploy/`, and an unknown `test "FAKE-99 ..."` Blood citation each makes the checker exit `1` (`KB-LINK`, `KB-MAP`, `KB-STORY`) naming file and line, and passes once reverted. | Run `python scripts/live.py HUB-01` (which executes the documentation checker before launching live containers) and verify exit `0` and redacted `.artifacts/HUB-01/` output. |
| `US-06` | `python scripts/docs/check_knowledge_base.py` exits `0`; every `stories/*.md` contract has `**Story.**`, `- **ACn:** Given/when/then`, and `Story \| Criterion \| Test` mapping every AC to an existing test function/method in `tests/`; `KB-STORY` validates all `STORY:` and Blood `test "<ID>"` citations. | Run `python scripts/live.py` checks referenced in the contracts (`HUB-01`, `HUB-02`, `PAIR-01`, `LIVE-01`, `LIVE-02`, `HOST-01`, `FIND-01`, `GROUP-01`, `RATE-01`, `VIEW-01`, `COST-01` as scoped per ticket/integration) and confirm each contract's live criterion matches the captured evidence. |
| `US-07` | `python scripts/docs/check_knowledge_base.py` exits `0`; `plans/documentation-findings/investigation.md` contains every `NN-findings.md` code defect and test-coverage gap; `git diff --name-only <base>...docs/linked-knowledge-base` changes only Markdown files and `docs/knowledge-base.json`. | Confirm `git status` and `python scripts/check.py all` pass with zero modifications to `src/**`, `deploy/**`, `scripts/*.py`, or `tests/**/*.py`/`tests/blood/**`. |

## 5. Out of Scope

- Any edit to product code (`src/**`, `deploy/**`, `scripts/*.py`) or automated/live tests (`tests/blood/**`, `tests/cases/**`, `tests/live/**`, `tests/support/**`), including renaming tests to add story ID citations.
- Fixing the 14 code defects or adding tests for the 6 coverage gaps discovered during the audit; all go to `plans/documentation-findings/investigation.md` for `/triage`.
- Physical DGX Spark / TrueNAS hardware acceptance trials tracked in `plans/spark-monitoring/proof.md`.

## 6. Tickets

### Wave 1

#### T01 — Skeleton, topic stubs, and temporary checker exclusions

- **Scope:** Prepare the conflict-free baseline so all ten capability tickets execute in parallel with passing Gate 1 checker runs. Stub the ten new topic files (`access/sessions.md`, `registration/reporting.md`, `registration/contracts.md`, `hardware/gpu.md`, `hardware/network.md`, `history/snapshot.md`, `history/freshness.md`, `discovery/peers.md`, `inference/panel.md`, `membership/matching.md`) with `#` title, breadcrumb, and scope line; link each stub from its capability `README.md` `## Topics` so `KB-REACH` passes; retarget the five cross-capability `#anchor` links (`access/hub.md:6`, `discovery/models.md:4`, `hardware/readings.md:4`, `history/window.md:4`, `engineering/README.md:26`) to the new stubbed topic files so parallel topic splits never trigger `KB-ANCHOR`; remove the duplicate `tests/support/agents.py` entry from `docs/specification/implementation.md:12`; set `docs/knowledge-base.json` `source_areas` to `["src/*", "deploy/*", "scripts/*.py"]`, temporary `excluded` to `["docs/adr/**", "docs/specification/*/stories/**"]`, and temporary `story_citation_patterns` to `[]`.
- **Mapped User Stories:** `US-01`, `US-02`, `US-05`
- **Blocked by:** none
- **Documents to update:** `docs/knowledge-base.json`, `docs/specification/implementation.md`, the 10 new topic stub files, `## Topics` in the 7 affected capability `README.md` files, and the 5 cross-capability anchor links.
- **Verification contract:** Gate 1: `python scripts/docs/check_knowledge_base.py` exits `0`. Gate 2: Fresh-reader check confirms every stubbed topic is reachable from `AGENTS.md` within three links.

### Wave 2 (10 parallel capability tickets — each Blocked by: `T01`)

Every Wave 2 ticket owns strictly its capability folder `docs/specification/<capability>/**`, its existing ADR(s) plus its disjoint new ADR number block, and its four fragments under `plans/linked-knowledge-base/fragments/` (`NN-glossary.md`, `NN-navigation.md`, `NN-findings.md`, `NN-coverage.md`). Gate 1 for every Wave 2 ticket: `python scripts/docs/check_knowledge_base.py` exits `0`. Gate 2 for every Wave 2 ticket: fresh-reader check on the capability's behavior, source mapping, and governing decisions (reached within three links from `AGENTS.md`), plus exercising the capability's documented live check per `docs/agents/verify.md`.

#### T02 — Access capability documentation

- **Scope:** Rewrite `docs/specification/access/README.md` (scope line, glossary link, tables, 4-column `Surface` owning `cendele hub init/serve/renew`, `GET/POST /login`, `GET/POST /logout`, `GET /`, `GET /assets/base.css`, `GET /assets/{file}`, clean `Topics`); split `hub.md` (volume init, issuer, TLS, renewal/reload) and `sessions.md` (HTTP dispatch, authority/origin/CSRF, sign-in, rate limits, cookies/sessions) in present-tense declarative form with exact symbols, paths, limits, and numbered flows; rewrite `stories/hub.md` to standard contract format with per-AC `Test contract`; update `docs/adr/0001-local-hub-trust.md` `Governs` line; add `docs/adr/0200-hub-scrypt-mmap-threshold.md` for `MALLOC_MMAP_THRESHOLD_=1048576`; write fragments `02-{glossary,navigation,findings,coverage}.md` (logging `state.c:175` missing busy timeout).
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-06`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/access/{README.md,hub.md,sessions.md,stories/hub.md}`, `docs/adr/0001-local-hub-trust.md`, `docs/adr/0200-hub-scrypt-mmap-threshold.md`, `plans/linked-knowledge-base/fragments/02-*.md`.
- **Live check:** `python scripts/live.py HUB-01` and `python scripts/live.py HUB-02`.

#### T03 — Registration capability documentation

- **Scope:** Rewrite `docs/specification/registration/README.md` (scope line, tables, 4-column `Surface` owning Spark pairing/detail/API/agent CLI/`install.sh`/`window.cendele`/`cendele:snapshot`/`cendele:disconnected`, proved `Outcomes to preserve`, clean `Topics`); split `pairing.md`, `reporting.md`, and `contracts.md` removing phantom `SeriesKey`, fixing `contracts.blood` validation and `roster.js` ownership, and adding exact limits/paths/symbols; rewrite `stories/pairing.md` to match proven test behavior with per-AC `Test contract`; update `docs/adr/0002-agent-identity.md` `Governs` line; add `docs/adr/0300-observation-reencode-and-browser-polling.md`; write fragments `03-{glossary,navigation,findings,coverage}.md` (logging the 5 code defects and `"No listener"`/co-location coverage gaps).
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-06`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/registration/{README.md,pairing.md,reporting.md,contracts.md,stories/pairing.md}`, `docs/adr/0002-agent-identity.md`, `docs/adr/0300-observation-reencode-and-browser-polling.md`, `plans/linked-knowledge-base/fragments/03-*.md`.
- **Live check:** `python scripts/live.py PAIR-01`.

#### T04 — Hardware capability documentation

- **Scope:** Rewrite `docs/specification/hardware/README.md` (scope line, `memory_total` inclusion, tables, no-standalone-surface statement linking `access`, `registration`, and `overview`, clean `Topics`); split `readings.md` (bounded Linux/PSI/thermal probes), `gpu.md` (GB10 `RM_USER_SHARED_DATA` vs NVML selection, freshness, fallback), and `network.md` (Ethernet/RDMA counters, RDMA-only `link`, rates, `hardware.js`/`snapshot.js` panel display); rewrite `stories/readings.md` with per-AC `Test contract` including Blood tests; update `docs/adr/0004-optional-hardware-probes.md` (add ACPI `device/path` rationale and missing `Governs` paths) and `docs/adr/0011-spark-driver-telemetry.md` (add timestamp-advance / 1.5 s monotonic expiry rationale and missing `Governs` paths); write fragments `04-{glossary,navigation,findings,coverage}.md`.
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-06`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/hardware/{README.md,readings.md,gpu.md,network.md,stories/readings.md}`, `docs/adr/0004-optional-hardware-probes.md`, `docs/adr/0011-spark-driver-telemetry.md`, `plans/linked-knowledge-base/fragments/04-*.md`.
- **Live check:** `python scripts/live.py HOST-01`.

#### T05 — History capability documentation

- **Scope:** Rewrite `docs/specification/history/README.md` (scope line, tables, 4-column `Surface` owning `window.cendele.history` and `cendele:{history,selection,reset}` while linking `registration` for `GET /api/v1/snapshot`, proved `Outcomes to preserve`, clean `Topics`); split `window.md` (accurate `anchor_time`, 900 s retention, eviction, `wall_epoch`, `history_revise`), `snapshot.md` (cursor format, `more`, 4 MiB / 8 MiB / 16 MiB `Retry-After: 1` caps, browser cache), and `freshness.md` (`"missing"`/`"stale"`/`"offline"`, series keys, SSR hooks, linking `registration/contracts.md` for disconnect); rewrite `stories/window.md` to match proven test behavior with per-AC `Test contract`; update `docs/adr/0003-receipt-time-window.md` `Governs` line; add `docs/adr/0500-fixed-wall-epoch-and-snapshot-bounds.md`; write fragments `05-{glossary,navigation,findings,coverage}.md` (logging `history.c:61,92` pending overwrite bug and the 4 test-coverage gaps).
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-06`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/history/{README.md,window.md,snapshot.md,freshness.md,stories/window.md}`, `docs/adr/0003-receipt-time-window.md`, `docs/adr/0500-fixed-wall-epoch-and-snapshot-bounds.md`, `plans/linked-knowledge-base/fragments/05-*.md`.
- **Live check:** `python scripts/live.py LIVE-01` and `python scripts/live.py LIVE-02`.

#### T06 — Discovery capability documentation

- **Scope:** Rewrite `docs/specification/discovery/README.md` (scope line, corrected `How it behaves` and `Where to change it`, tables, 4-column `Surface` owning `/etc/cendele/agent.json` and local `/metrics` + `/v1/models` scraping while linking `access`/`registration` for routes/assets, clean `Topics`); split `models.md` (allowlist, backoff 1/2/4, `/metrics` & `/v1/models`, missed-tick generation rotation, redaction, 40 KiB cap, Hub panel) and `peers.md` (numbered netlink/proc flow, single cached worker path, `count > 1` wildcard listener check); rewrite `stories/models.md` aligned with loopback tests and per-AC `Test contract`; fix `docs/adr/0005-bounded-local-discovery.md` to one paragraph + complete `Governs` and update `docs/adr/0010-agent-http-dependencies.md` `Governs`; add `docs/adr/0600-model-name-redaction-and-bucket-shedding.md`; write fragments `06-{glossary,navigation,findings,coverage}.md` (logging `metrics.blood:102-105` and `peers.c:100-109`).
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-06`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/discovery/{README.md,models.md,peers.md,stories/models.md}`, `docs/adr/0005-bounded-local-discovery.md`, `docs/adr/0010-agent-http-dependencies.md`, `docs/adr/0600-model-name-redaction-and-bucket-shedding.md`, `plans/linked-knowledge-base/fragments/06-*.md`.
- **Live check:** `python scripts/live.py FIND-01`.

#### T07 — Inference capability documentation

- **Scope:** Rewrite `docs/specification/inference/README.md` (scope line, tables, no-standalone-surface statement linking `access`, `registration`, and `overview`, clean `Topics`); update `performance.md` (declarative form, types/paths/limits, separate `first_count` vs `p95_ms` prerequisites, `"service"`/engine overlap withholding, conflict clearing, `available == false`) and author `panel.md` (`panel.blood`, `inference.js`, `inference.css` cards, sparklines, stale/insufficient/gap rendering); rewrite `stories/performance.md` matching actual UI and `RATE-01` test proof with per-AC `Test contract`; update `docs/adr/0007-service-counter-identity.md` `Governs`; add `docs/adr/0700-bounded-percentile-and-scope-withholding.md`; write fragments `07-{glossary,navigation,findings,coverage}.md` (logging the unavailability-reason test/UI gap).
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-06`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/inference/{README.md,performance.md,panel.md,stories/performance.md}`, `docs/adr/0007-service-counter-identity.md`, `docs/adr/0700-bounded-percentile-and-scope-withholding.md`, `plans/linked-knowledge-base/fragments/07-*.md`.
- **Live check:** `python scripts/live.py RATE-01`.

#### T08 — Membership capability documentation

- **Scope:** Rewrite `docs/specification/membership/README.md` (scope line, corrected `How it behaves`, tables, 4-column `Surface` owning `GET /matches` and `POST /api/v1/matches/{id}/{confirm,dismiss}` while linking `registration` for `GET /api/v1/snapshot` and `access` for `GET /`, clean `Topics`); split `matching.md` (reported `Observation.addresses`, streaks, competing heads/endpoints, `basis` wire values, eligibility, same-slot `history_revise`, `state.pending`) and `review.md` (overview `#membership` panel, `/matches` UI, HTTP auth/CSRF/`400`/`409`/`503`, `retain_choice` stale downgrade, shared `/data/hub.db` `user_version` 1→2 validation); rewrite `stories/review.md` using `"Serving Spark"` instead of `"head"` and matching proven `GROUP-01`/`VIEW-01`/`RATE-01` tests with per-AC `Test contract`; update `docs/adr/0006-membership-evidence.md` accuracy and `Governs`; add `docs/adr/0800-durable-match-choices-and-revision-concurrency.md`; write fragments `08-{glossary,navigation,findings,coverage}.md` (logging `decisions.blood:97-131`, `decisions.blood:155-169`, and `GROUP-01` coverage gaps).
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-06`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/membership/{README.md,matching.md,review.md,stories/review.md}`, `docs/adr/0006-membership-evidence.md`, `docs/adr/0800-durable-match-choices-and-revision-concurrency.md`, `plans/linked-knowledge-base/fragments/08-*.md`.
- **Live check:** `python scripts/live.py GROUP-01`.

#### T09 — Overview capability documentation

- **Scope:** Rewrite `docs/specification/overview/README.md` (scope line, accurate `What it owns`, tables, 4-column `Surface` owning `?at=BOOT.SLOT` URL selection and timeline UI controls while linking `access` and `registration` for `/` and `/sparks/{agentId}`, clean `Topics`); rewrite `timeline.md` in declarative present tense with exact paths/symbols/limits, Hub slot naming (`?at=BOOT.SLOT`), trace identity keys, `item.eligible`, `#earlier`/`#later`/`End`/`#back-live`/ARIA, representative engine and busiest-port summary, CSS breakpoints, and numbered `Respond to losses` linking `registration/contracts.md` and `history/freshness.md`; rewrite `stories/timeline.md` with full proved `VIEW-01` ACs and per-AC `Test contract`; update `docs/adr/0008-shared-selection.md` `Governs`; add `docs/adr/0900-representative-engine-and-busiest-port.md`; write fragments `09-{glossary,navigation,findings,coverage}.md` (logging the 3 `timeline.js`/`page.blood` defects).
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-06`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/overview/{README.md,timeline.md,stories/timeline.md}`, `docs/adr/0008-shared-selection.md`, `docs/adr/0900-representative-engine-and-busiest-port.md`, `plans/linked-knowledge-base/fragments/09-*.md`.
- **Live check:** `python scripts/live.py VIEW-01`.

#### T10 — Measurement capability documentation

- **Scope:** Rewrite `docs/specification/measurement/README.md` (scope line, tables including `records.blood`/`resources.blood` and all tests, 4-column `Surface` for `cendele measure compare`, clean `Topics`); rewrite `comparison.md` in declarative present tense with Blood types, paths, strict CLI contract/exit codes/exclusive `0600` output, hard rejections vs assessment reasons, all cost/scope rules, rate formulas, target scopes, minimum 3 pairs, `duplicate_half`, `changed_elapsed_s`, `idle-*` null deltas, reason propagation, and ADR `0009` link; trim and fix `tests/hardware/protocol.md` (scope-first opener, remove duplicated CLI schema/formulas by linking `comparison.md`, fix `elapsed_s`/placement/inconclusive statements); rewrite `stories/comparison.md` with full proved `COST-01` ACs and per-AC `Test contract`; fix `docs/adr/0009-paired-overhead-evidence.md` to one paragraph (folding target-miss preservation) and complete `Governs`; write fragments `10-{glossary,navigation,findings,coverage}.md` (logging the 3 `report.blood`/`main.blood` defects).
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-06`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/measurement/{README.md,comparison.md,stories/comparison.md}`, `tests/hardware/protocol.md`, `docs/adr/0009-paired-overhead-evidence.md`, `plans/linked-knowledge-base/fragments/10-*.md`.
- **Live check:** `python scripts/live.py COST-01`.

#### T11 — Engineering capability and verification playbook documentation

- **Scope:** Update `docs/specification/engineering/README.md` (`What it owns` including build/staging scripts and harnesses, accurate `Conventions` matching `scripts/build.py` for `shared`, Hub-only flat assets, and `CENDELE_TESTING`, and `Architectural decisions` linking the two new engineering ADRs); fix `docs/agents/verify.md` (add `curl` source and NVIDIA `580.196.07` downloads, Chromium usage in `check.py`/fixtures, clarify `live.py all` includes offline `COST-01`, move manual physical Spark and `ldd` checks with `nvidia-COPYING` out of `Gate 1 deterministic checks reference`); add `docs/adr/1100-blood-ffi-ssr-stack.md` and `docs/adr/1101-single-role-feature-staging.md`; write fragments `11-{glossary,navigation,findings,coverage}.md` (logging `scripts/build.py:174-177`, `deploy/hub/Dockerfile:5,70,79`, and `scripts/harness.py:65-67`).
- **Mapped User Stories:** `US-02`, `US-03`, `US-04`, `US-05`, `US-07`
- **Blocked by:** `T01`
- **Documents to update:** `docs/specification/engineering/README.md`, `docs/agents/verify.md`, `docs/adr/1100-blood-ffi-ssr-stack.md`, `docs/adr/1101-single-role-feature-staging.md`, `plans/linked-knowledge-base/fragments/11-*.md`.
- **Live check:** `python scripts/check.py HUB-01` and `python scripts/live.py HUB-01`.

### Wave 3

#### T12 — Consolidation, shared indexes, findings handoff, and fresh-reader verification

- **Scope:**
  1. Merge all `plans/linked-knowledge-base/fragments/02..11-*.md` into `GLOSSARY.md` (all terms in three-line `**Term**:` / definition / `_Avoid_:` form plus `Dismissed match` and `Serving Spark`), `docs/adr/README.md` (including `## Engineering` and every new ADR), `docs/README.md`, `docs/REPO_NAVIGATION_MAP.md` (adding all `tests/blood/<cap>/**/*.blood` paths), `docs/specification/README.md`, `docs/specification/implementation.md`, `docs/specification/references.md`, `docs/specification/stories.md`, and `docs/DOCUMENTATION_GOVERNANCE.md`.
  2. Update `docs/knowledge-base.json` to remove every temporary `excluded` entry (`"excluded": []`) and enable `"story_citation_patterns": ["STORY:([A-Z]+-[0-9]{2})", "test \"([A-Z]+-[0-9]{2})\\b"]`.
  3. Write `plans/documentation-findings/investigation.md` consolidating all `NN-findings.md` code defects and test-coverage gaps, ready for `/triage`.
  4. List every ADR ending with `The reason for this choice was not recorded.` in the Proof Bundle for user review.
  5. Run the negative-path checker test in a scratch copy (broken link → `KB-LINK`, unmapped file in `deploy/` → `KB-MAP`, unknown Blood `test "FAKE-99 ..."` citation → `KB-STORY`) confirming exit `1`, then clean up and confirm exit `0`.
  6. Run the 10-question fresh-reader check starting from `AGENTS.md`:
     1. Where is the behavior of `membership` corroboration described?
     2. Which capability owns `deploy/agent/install.sh`?
     3. What must be updated when an entry point is added?
     4. Where is the decision behind keeping one volatile 900-second window recorded, and what was its reason?
     5. Where is the documentation checker run?
     6. What does `Memory pressure` mean, and what word should be avoided?
     7. Which test proves that expired shared GPU counters are withheld and recover?
     8. How is a change verified against the running system?
     9. Which entry points does `access` expose, and who may call them?
     10. What may an administrator do with `Review match` (`GROUP-01`), and how is it confirmed?
- **Mapped User Stories:** `US-01`, `US-02`, `US-03`, `US-04`, `US-05`, `US-06`, `US-07`
- **Blocked by:** `T02`, `T03`, `T04`, `T05`, `T06`, `T07`, `T08`, `T09`, `T10`, `T11`
- **Documents to update:** `GLOSSARY.md`, `docs/adr/README.md`, `docs/README.md`, `docs/REPO_NAVIGATION_MAP.md`, `docs/specification/README.md`, `docs/specification/implementation.md`, `docs/specification/references.md`, `docs/specification/stories.md`, `docs/DOCUMENTATION_GOVERNANCE.md`, `docs/knowledge-base.json`, `plans/documentation-findings/investigation.md`.
- **Verification contract:** Gate 1: `python scripts/docs/check_knowledge_base.py` exits `0` with zero temporary exclusions; `git diff --name-only <base>...docs/linked-knowledge-base` contains only Markdown files and `docs/knowledge-base.json`; negative-path scratch check exits `1` on `KB-LINK`, `KB-MAP`, and `KB-STORY`. Gate 2: 10-question fresh-reader check passes within three links from `AGENTS.md` matching code; `python scripts/check.py all` exits `0` and live verification runs per `docs/agents/verify.md`.
