# Verification playbook

How to prove a change against the running system. `verify` reads this page for Gate 2.

## Prerequisites and environment setup/teardown

From the repository root, run `python --version` (3.11+) and `git rev-parse --show-toplevel`. The documentation checks need no services or teardown.

## Fast per-ticket / per-bug live checks

Open [AGENTS.md](../../AGENTS.md) and follow its four workflow links. Verify the plans layout, five classifications, decision index and quality command. Run `python scripts/docs/check_knowledge_base.py --format json` and confirm zero findings. This exercises the documentation tool only. There is no application entry point to verify.

## Human-gated full sweeps

There is no Cendelë sweep command. Changes to live machines and full Tengwar cluster sweeps require direct user authorization.

## Gate 1 deterministic checks reference

- `python scripts/docs/check_knowledge_base.py`
