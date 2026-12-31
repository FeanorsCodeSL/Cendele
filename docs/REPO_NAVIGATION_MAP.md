# Repository navigation map

Task → the guide to read, the source to change and the tests that prove it.

| Task | Guide | Source | Tests |
|---|---|---|---|
| Change the documentation or its check | [Documentation governance](DOCUMENTATION_GOVERNANCE.md) | `docs/`, `docs/knowledge-base.json` | `python scripts/docs/check_knowledge_base.py` |
| Change a convention or a rule shared by every capability | [Engineering](specification/engineering/README.md) | `scripts/docs/` | `python scripts/docs/check_knowledge_base.py` |
| Change Hub access and trust | [Access](specification/access/README.md) | `src/access/**`, `deploy/hub/**` | `tests/blood/access/hub/*.blood`, `tests/cases/HUB-*.py`, `tests/live/HUB-*.py` |
| Build, package, and test a release | [Engineering](specification/engineering/README.md) | `workspace.blood`, `.dockerignore`, `scripts/*.py`, `.github/workflows/**`, `tests/support/**`, `tests/blood/**` | `python scripts/check.py all`, `python scripts/live.py all`, `python scripts/check.py INST-01`, `python scripts/live.py INST-01` |
| Register a Spark and see its first reading | [Registration](specification/registration/README.md) | `src/registration/**`, `deploy/agent/**` | `tests/blood/registration/**/*.blood`, `tests/cases/PAIR-01.py`, `tests/live/PAIR-01.py` |
| Remove an agent or retry a purge | [Agent installation](specification/registration/pairing.md) and [Install contract](specification/engineering/stories/install.md) | `deploy/agent/removal.sh`, `deploy/agent/uninstall.sh`, `deploy/agent/install-agent.sh`, `scripts/package.py` | `tests/cases/INST-01.py`, `tests/live/INST-01.py` |
| Read Spark hardware and link traffic | [Hardware](specification/hardware/README.md) | `src/hardware/**` | `tests/blood/hardware/agent/*.blood`, `tests/cases/HOST-01.py`, `tests/live/HOST-01.py` |
| See the memory the agent itself uses | [Agent memory](specification/hardware/readings.md#agent-memory) | `src/registration/sampler.blood`, `src/hardware/panel.blood` | `tests/blood/registration/**/*.blood`, `tests/cases/HOST-03.py`, `tests/live/HOST-03.py` |
| Inspect history and identify missing readings | [History](specification/history/README.md) | `src/history/**` | `tests/blood/history/hub/*.blood`, `tests/cases/LIVE-01.py`, `tests/live/LIVE-01.py`, `tests/cases/LIVE-02.py`, `tests/live/LIVE-02.py` |
| Discover local services and model changes | [Discovery](specification/discovery/README.md) and [listener selection](specification/discovery/peers.md#listener-selection) | `src/discovery/**` | `tests/blood/discovery/**/*.blood`, `tests/native/discovery/listeners.c`, `tests/cases/FIND-01.py`, `tests/live/FIND-01.py` |
| Change which paths an engine is asked, its identity or a `limited` reason | [Identity](specification/discovery/models.md#identity) and [requests by engine](specification/discovery/models.md#requests-by-engine) | `src/discovery/requests.blood`, `src/discovery/local.blood`, `src/discovery/native/discovery.c` | `tests/blood/discovery/agent/requests_tests.blood`, `tests/cases/FIND-02.py`, `tests/live/FIND-02.py` |
| Recognise an engine process, its address or its coordination port | [Process scan](specification/discovery/peers.md#process-scan) | `src/discovery/native/candidates.c`, `src/discovery/native/processes.c`, `src/discovery/native/peers.c` | `tests/native/discovery/candidates.c`, `tests/cases/FIND-01.py` |
| Read generation, queue, cache and latency | [Inference](specification/inference/README.md) | `src/inference/**` | `tests/blood/inference/hub/*.blood`, `tests/cases/RATE-0*.py`, `tests/live/RATE-0*.py` |
| Confirm workers and resolve uncertain matches | [Membership](specification/membership/README.md) and [slot assignment](specification/history/window.md) | `src/membership/**`, `src/history/window.blood`, `src/access/registry.blood` | `tests/blood/membership/hub/*.blood`, `tests/cases/GROUP-01.py`, `tests/live/GROUP-01.py`, `tests/cases/GROUP-02.py`, `tests/live/GROUP-02.py` |
| Trace a slowdown on the shared timeline | [Overview](specification/overview/README.md) | `src/overview/**` | `tests/cases/VIEW-01.py`, `tests/live/VIEW-01.py` |
| Compare every model on the overview | [Compare every model](specification/overview/services.md) | `src/overview/page.blood`, `src/overview/assets/services.js` | `tests/cases/VIEW-02.py`, `tests/live/VIEW-02.py` |
| Compare monitoring overhead across placements | [Measurement](specification/measurement/README.md) | `src/measurement/**`, `tests/hardware/**` | `tests/blood/measurement/measure/*.blood`, `tests/cases/COST-01.py`, `tests/live/COST-01.py` |
