# Membership
[System specification](../README.md)

## What it owns

Membership evidence, the review queue, persisted administrator choices and service eligibility for cluster totals.

## How it behaves

A head serves a model. A worker can join without serving its own endpoint. Three consecutive matching observations allow automatic grouping. An unresolved link with a worker signal creates a review item.

## Where to change it

Change evidence comparison in `matcher.blood`, saved decisions in `decisions.blood` and the review surface in `review.blood`.

## Source and verification

[Source](../../../src/membership/package.blood) · [Product contract](stories/review.md) · [Verification playbook](../../agents/verify.md)

## Outcomes to preserve

An ambiguous service contributes no throughput or queue count until resolved. A decision cannot silently migrate to a changed model, service run or worker set. A changed association leaves earlier observations intact.

## Surface

| Entry | Result |
|---|---|
| `/matches` | Review evidence and resolve a candidate |
| `POST /api/v1/matches/{id}/confirm` | Confirm a current revision |
| `POST /api/v1/matches/{id}/dismiss` | Keep a candidate separate |
| `GET /api/v1/snapshot` | Return group identity and coverage |

## Architectural decisions

- [Require corroboration before grouping workers](../../adr/0006-membership-evidence.md)

## Topics

- [Worker corroboration and matching](matching.md): Peer socket corroboration, three-tick streaks, competing endpoints, and eligibility.
- [Review and apply a worker match](review.md)
- [Product contract](stories/review.md)
