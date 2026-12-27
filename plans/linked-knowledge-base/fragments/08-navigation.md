# Fragment 08: Membership navigation and index updates

Shared index and navigation updates for `T12` consolidation.

## `docs/adr/README.md`

Under `## Membership`:

```markdown
- [Require corroboration before grouping workers](0006-membership-evidence.md)
- [Persist match choices in Hub storage with revision checks and provider sentinel](0800-durable-match-choices-and-revision-concurrency.md)
```

## `docs/REPO_NAVIGATION_MAP.md`

Replace the `Membership` row so its `Tests` column includes the Hub Blood matcher unit tests:

```markdown
| Confirm workers and resolve uncertain matches | [Membership](specification/membership/README.md) | `src/membership/**` | `tests/blood/membership/hub/matcher_tests.blood`, `tests/cases/GROUP-01.py`, `tests/live/GROUP-01.py` |
```

## `docs/specification/README.md`

Update the `Membership` row under `## Capabilities`:

```markdown
| [Membership](membership/README.md) | Corroborated worker grouping, three-tick streaks, competing-endpoint detection, administrator match review, and persisted match choices |
```

Under `## Journeys`, step 2 may link both topics or keep `membership/review.md`:

```markdown
2. [Identify a local model](discovery/models.md), [match](membership/matching.md) and [review its workers](membership/review.md).
```

## Unchanged shared pages

- `docs/specification/stories.md`: row `| [Membership](membership/stories/review.md) | GROUP-01 |` already matches.
- `docs/specification/implementation.md`: row `| `src/membership/**` | [Membership](membership/README.md) |` already covers all nine files under `src/membership/`.
- `docs/DOCUMENTATION_GOVERNANCE.md`: no membership-specific changes required.
- `docs/specification/references.md`: no membership-specific external references.
