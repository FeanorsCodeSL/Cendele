# Repository navigation map

Task → the guide to read, the source to change and the tests that prove it.

| Task | Guide | Source | Tests |
|---|---|---|---|
| Change the documentation or its check | [Documentation governance](DOCUMENTATION_GOVERNANCE.md) | `docs/`, `docs/knowledge-base.json` | `python scripts/docs/check_knowledge_base.py` |
| Change a convention or a rule shared by every capability | [Engineering](specification/engineering/README.md) | `scripts/docs/` | `python scripts/docs/check_knowledge_base.py` |
| Change Hub access and trust | [Access](specification/access/README.md) | `src/access/**`, `deploy/hub/**` | `tests/cases/HUB-*.py`, `tests/live/HUB-*.py` |
| Build and test a release | [Engineering](specification/engineering/README.md) | `workspace.blood`, `.dockerignore`, `scripts/*.py`, `tests/support/**` | `python scripts/check.py all` |
