# Issue tracker

Where work is tracked, where local plans live, and what pull requests include. The workflow skills read this page before starting or closing work.

## Tracker

Active plans and implementation tickets live locally under `plans/<slug>/` during execution and are removed at close-out once project documentation is updated. Public bug reports and feature proposals live in this repository's GitHub Issues. Do not create or mutate GitHub issues, pull requests, or project boards without explicit user authorization.

## Plans

Keep each active investigation in `plans/<slug>/investigation.md`, the design specification in `plans/<slug>/spec.md`, and local task tickets under `plans/<slug>/issues/`. Delete `plans/<slug>/` at close-out after updating the affected project documentation and verifying `python scripts/docs/check_knowledge_base.py`.

## Pull requests

Summarize what changed, how Gate 1 and applicable Gate 2 checks were verified, and the independent Gate 3 review result. Include one `Fixes #<issue>` line per resolved GitHub issue. Investigation-only work leaves issues open.
