# ADR-0027: a shared air date is ambiguity, not invalid configuration

- Status: accepted
- Date: 2026-08-22
- Scope: how the TV module indexes dated episode locators
- Builds on: ADR-0015 (target-local media claims), ADR-0023 (claim selection policy)
- Found by: the Phase 2 slice 2.3 Docker acceptance, seeding the library the
  slice 2.0 capture recorded

## Context

`TvModule._build_state` indexed dated episodes with `_insert_unique` on
`(air_date, daily_part)`, the same helper that guards `(season, number)` and the
season-scoped absolute locators. Two episodes sharing an air date therefore
raised `ambiguous episode locator`, and because that happens while the record is
being built, the failure is not a non-match — it rejects the whole series.

The first real library we tried to store broke on it. Breaking Bad's season-0
minisodes were all released on 2009-02-17, so the series the ecosystem capture
recorded — an ordinary, popular show, taken from a stock Sonarr — could not be
stored in Solarr at all. Same-day releases are not an edge case: batch-released
specials, double episodes, and streaming season drops all produce them.

ADR-0015 already distinguishes invalid module configuration from an ordinary
non-match, and the module already had the right pattern for the other locator
that can legitimately collide: absolute numbers are gathered as candidates and
only indexed for unscoped lookup when exactly one episode claims them, so
ambiguity costs that one lookup rather than the record. Dated locators were the
outlier, and nothing justified the difference.

## Decision

**A dated locator is not unique, and a shared date is unresolvable rather than
invalid.**

1. Dated locators are collected as candidates by `(air_date, daily_part)` and
   indexed only where exactly one episode holds that pair.
2. A dated interpretation naming a date several episodes share produces **no
   claim**. Nothing in such a release says which episode it is, so the honest
   answer is silence, not a guess and not an error.
3. Storing the record succeeds, and every other locator of that record — season
   and episode, absolute, scoped alias — keeps resolving normally.
4. `daily_part` keeps its job: two episodes on one date with different parts
   stay individually addressable. It disambiguates where the data does; it is
   not a requirement the data must satisfy.
5. `(season, number)` and the season-scoped absolute locators keep their
   uniqueness invariant. Those really are unique in a well-formed record, and
   a collision there is a configuration error worth refusing.

## Consequences

- Solarr can store the libraries its users actually have. This defect made an
  arbitrary fraction of real series unstorable, and no unit test had caught it
  because every fixture gave its episodes distinct dates.
- Daily-show resolution is unchanged where dates are distinct, which is the case
  daily numbering exists for.
- A user whose series has same-day episodes loses date-based matching for those
  episodes only. If that turns out to matter, the fix is more evidence in the
  release (a part number, an episode title), not a rule that picks one episode
  arbitrarily.
- The general lesson is recorded here deliberately: uniqueness invariants over
  *observed* metadata are claims about the world, and the world is under no
  obligation to honour them. `_insert_unique` remains for the two locators
  where the invariant is structural.

## Alternatives considered

**Resolve to the lowest-numbered episode on that date.** Deterministic and
wrong: it silently attributes a release to an episode nobody said it belonged
to, and ADR-0023's selection policy exists so that ambiguity surfaces rather
than being resolved by tie-break.

**Keep the raise and have callers pre-deduplicate.** That is the same rule with
the burden moved: every importer, every API caller, and every seeder would have
to mangle real data — dropping or inventing air dates — to make it storable.

**Make `daily_part` mandatory and auto-assign it per date.** It would restore
uniqueness by manufacturing a fact. A synthetic part number would then leak into
matching and into the compatibility surfaces as though the release carried it.
