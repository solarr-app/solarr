# ADR-0008: register the korean `251019` date case as a known divergence

- Status: accepted (user decision, "fix everything" review session)
- Date: 2026-08-17
- Scope: `packages/parser/tests/corpus_map.py` `DIVERGENT_CASES` (one entry);
  no parser behaviour changed

## Context

`sonarr/mini_series_episode_parser_fixture::should_parse_korean_series_episode`
case 004 (`백번의 추억.E12.251019…`) expects air date `2025-01-19`. Its six
sibling cases in the same group read the identical six-digit token as
YY-MM-DD (`251015` → `2025-10-15`, `251016` → `2025-10-16`). The token
`251019` under that rule is `2025-10-19`; the expected `2025-01-19` matches no
consistent reading (as YY-M-DD it would need the token `250119`).

This is the same class as ADR-0005's founding case: the corpus contradicts
*itself*, so no implementation can satisfy the whole group.
`docs/divergences.md` D-2 records it and reads it as an upstream typo; the
write-up's action item — report to Sonarr rather than silently registering —
predates this ADR.

## Decision

Register the case in `DIVERGENT_CASES` now (strict-xfail per ADR-0005), so
the exit gate is a hard assertion over every non-contradictory case, while
keeping the upstream report as the follow-up: if Sonarr fixes the fixture,
the next corpus re-extraction removes the entry; if Sonarr defends the value,
this ADR gets amended with their reasoning.

ADR-0005's "new entries require an ADR" guardrail is what this document
satisfies. The bar remains: an entry needs a demonstrated *self*-contradiction
in the corpus, not merely a case we fail.

## Consequences

- Suite: 1 failed → 0 failed; strict-xfails 1 → 2. The case stays visible in
  the category totals (`episodes` counts it as non-passing) and a change in
  the surrounding behaviour flips it to a loud failure.
- Follow-up (human): file the Sonarr issue referencing the group's internal
  inconsistency.
