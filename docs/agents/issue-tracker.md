# Issue tracker

Where work is tracked, where plans live and where proof is posted. The workflow skills read this page before they create, claim or close work.

## Tracker

Use FeanorsCodeSL GitHub Project #2 (Fëanor’s Code, Pattern A). Epics belong to FeanorsCodeSL/company. Executable sub-issues and bugs belong to the Cendelë project repository. Resolve its slug from the Git remote and confirm the Product field before any board operation. With no remote, work stays local. Use native sub-issue and blockedBy links.

Use Inbox for triage, Next for approved work, Doing for an active claim, Waiting on someone for input or merge, and Done for closed delivery. Use the workspace board helper's claim command on an open, unblocked ticket before starting delivery. Record the worktree and session. A conflicting claim stops that claim attempt.

## Plans

Keep each investigation in `plans/<slug>/investigation.md` and the approved destination in `plans/<slug>/spec.md`. Link the Epic to the specification.

## Proof Bundles and pull requests

Post the Glass-Box Proof Bundle to each delivered ticket and the draft delivery PR. Include one `Closes #<ticket>` line per delivered ticket and `Closes FeanorsCodeSL/company#<epic>` for a completed parent. Investigation-only PRs leave their issues open. After an authorized merge, verify closure and Done for each delivered item.
