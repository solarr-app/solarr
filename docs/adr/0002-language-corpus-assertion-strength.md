# ADR-0002: Language corpus assertions — containment by default, equality where the corpus pins the set

- Status: accepted (implemented; the loop decides its own design questions —
  an ADR is read after the fact, not approved before the loop resumes)
- Date: 2026-08-14
- Scope: `packages/parser/tests/corpus_map.py` (language adapters); amends
  ADR-0001 Decision 6
- Supersedes: nothing; amends ADR-0001

## Context

The language category (473 mapped cases) is blocked: `_languages` in
`corpus_map.py` asserts that `frozenset(parse_languages(title))` **equals**
the group's expected set, but the upstream tests these groups were extracted
from assert that the expected language is **contained** in the result
(`Should().Contain(...)`). Upstream group names encode one language
(`should_parse_language_german`), yet many of their release names
legitimately carry several (`Eng Fre Ger Ita Por Spa …`).

Under equality the corpus contradicts itself — this is provable from the
fixtures alone, no upstream knowledge required:

- Six sonarr release names each appear in two or three language groups with
  different expected sets in the same fixture
  (`sonarr/language_parser_fixture.yaml`; e.g. `Series S02 (1999–2003)
  [BDRemux 1080p AVC Esp DD2.0,Ing DTS-HD5.1,Cat DD2.0 Subs][HD-Olimpo]
  [PACK]` sits in `should_parse_language_english`,
  `should_parse_language_catalan`, and
  `should_parse_english_spanish_and_catalan`). One
  `frozenset(parse_languages(t))` cannot equal three different sets. 13
  cases, at most 6 satisfiable.
- Systemically, a conservative scan finds 29/76 sonarr and 16/66 radarr
  single-language cases whose names carry 2+ languages. Realistic ceiling
  for the category as mapped today: ~85–90%, with ~45+ cases no
  implementation can pass.
- `Series.Title.S02E10.…German.DL.BD.x264-TVS` sits in
  `should_parse_language_german` (`{GERMAN}` under equality) while
  `should_add_original_language_to_german_release_with_dl_tag` requires the
  same rule to produce `{GERMAN, ORIGINAL}`.
- radarr `should_not_parse_wrong_language_in_title` (parser_fixture, 7
  cases) is mapped to equality-`{ENGLISH}`, while radarr
  `should_parse_language_unknown` requires `{UNKNOWN}` for names with no
  language token. Both go through `parse_languages`, so no rule satisfies
  both. The `ENGLISH` expectation comes from Radarr's *movie* path
  (`ParseMovieTitle` defaults empty languages to English), not from
  `LanguageParser.ParseLanguages`.

These failures would not be parser divergences — the parser's output would
be correct; the assertion shape is wrong. Leaving them poisons the
pass-rate meter (ADR-0001: "the per-category pass table is the Phase 0
progress meter") and hides real regressions in a permanent 10–15% failure
band.

## Decision 1: two assertion tiers for language groups

`_languages` gains a containment mode; each language group is assigned a
tier. The registry (not the fixtures) records the tier — fixtures remain
untouched extraction output.

**Tier A — equality** (the corpus pins the full set). Groups where the
group name or the case data states the *complete* expected set:

- `should_parse_language_unknown` (both projects): must equal `{UNKNOWN}`
  exactly. Containment would be vacuous here — `UNKNOWN` alongside a
  detected language is a parser bug by construction (ADR-0001 Decision 3).
- All explicitly multi-language groups, whose names enumerate the set:
  `should_parse_language_french_english`, `should_parse_hindi_and_english`,
  `should_parse_spanish_and_catalan`,
  `should_parse_english_spanish_and_catalan`,
  `should_parse_english_and_ukranian`, `should_parse_turkish_and_ukranian`,
  `should_parse_language_russian_and_georgian`,
  `should_parse_language_english_french_german_italian_portuguese_spanish`,
  and radarr equivalents.
- Groups asserting per-case expected values (`_expected_language`,
  subtitle-language adapters): unchanged, already per-case-pinned.

**Tier B — containment** (`want <= frozenset(parse_languages(title))`):

- All single-language `should_parse_language_*` groups. This is exactly
  upstream's `Should().Contain(...)` semantics — we restore, not weaken,
  the extracted assertion.
- `should_add_original_language_to_german_release_with_dl_tag`
  (`{GERMAN, ORIGINAL}` ⊆ result) and
  `should_add_original_language_and_english_to_german_release_with_ml_tag`
  (`{GERMAN, ORIGINAL, ENGLISH}` ⊆ result): these test that a rule *adds*
  languages, not the full set.

**Tier B with exclusion** (containment plus a must-not-contain set):

- `should_not_add_original_language_to_german_release_when_title_contains_web_dl`:
  `GERMAN` ∈ result **and** `ORIGINAL` ∉ result. Pure containment cannot
  express what this group exists to assert (the absence of `ORIGINAL`);
  pure equality re-imports the multi-language contradiction. The adapter
  grows an optional `absent=` parameter for this shape.

### Over-detection guard

The known cost of containment: a degenerate parser that emits every
language for every name passes all Tier B groups. Tier A is the guard —
such a parser fails every `should_parse_language_unknown` case (equality
`{UNKNOWN}`), every multi-language group (full set pinned), and the
exclusion group. The corpus as tiered still rejects both degenerate
extremes (detect-nothing and detect-everything).

## Decision 2: `should_not_parse_wrong_language_in_title` remaps to equality-`{UNKNOWN}`

The group's intent is "a language word inside the *title* is not a language
tag" (`The.Italian.Movie.2025.720p.BluRay.X264-AMIABLE` → Italian not
detected). Upstream asserts `ENGLISH` only because Radarr's movie path
defaults an empty language list to English — an application-policy default,
not parser output. Per ADR-0001 Decision 3, our parser is media-neutral and
emits `(Language.UNKNOWN,)` when nothing is detected; consumer-side
defaulting (English for movies) is app policy, same bucket as numeric
language IDs.

Therefore: keep the group on `parse_languages`, remap its expectation from
`{ENGLISH}` to `{UNKNOWN}`, Tier A equality. This makes it consistent with
`should_parse_language_unknown` and actually *strengthens* the test (it now
fails if the wrong language IS detected, which equality-`{ENGLISH}` also
did, but without demanding an English default the parser must not have).

Record in the Phase 0 divergence write-up as an **adapter translation**,
not a parser divergence: upstream's movie-path English default ⇒ our
`UNKNOWN`; Solarr's movie media-type module owns the English default when
Phase 1 consumes the parser.

## Decision 3: ADR-0001 Decision 6 amendment

Decision 6's "Mapped(category, adapter) — adapter builds its expectation …
then asserts" is amended with:

> A Mapped adapter asserts at the strength the upstream test asserted.
> Where upstream asserts containment (`Should().Contain`), the adapter
> asserts containment; equality is used only where upstream pins the full
> set or where the semantics demand it (empty-detection groups). The
> registry documents which tier each group uses. Assertion strength is an
> adapter property recorded in `corpus_map.py`, never a fixture edit.

This keeps the policy honest: "Mapped" never claimed equality specifically,
but the harness silently implemented it; now the strength is explicit.

## Rejected alternatives

1. **Transcribe full expected sets per case** (fixture `expectedLanguages`
   field, keep equality). Strongest spec, but it authors expectations
   upstream never asserted (~45 names), and fixtures are extraction
   output — hand-editing breaks the "corpus is extracted, not written"
   property and the re-extraction reconciliation story.
2. **Split groups** (move multi-language names into new mixed groups).
   Same authoring problem plus fixture edits.
3. **Accept ~45 permanent failures as divergences.** Cheap now, but it
   poisons the pass-rate meter permanently and mislabels correct output as
   divergence.
4. **Make `parse()` default empty languages to English on the movie path.**
   Requires the parser to know it is parsing a movie — exactly the
   media-kind discriminator ADR-0001 Decision 1 rejects.

## Consequences

- `corpus_map.py` changes: `_languages` gains containment mode +
  `absent=` exclusion support; the language tables record tiers; the
  radarr `parser_fixture` entry for `should_not_parse_wrong_language_in_title`
  changes from `_languages(Language.ENGLISH)` to Tier A `{UNKNOWN}`.
  `test_adapters.py` gains monkeypatched coverage for both new assertion
  shapes before implementation resumes (ADR-0001 Decision 6 discipline).
- No fixture file changes. Re-extraction reconciliation is unaffected.
- Tier B groups assert less than the old (unsatisfiable) equality. If,
  during implementation, a Tier A multi-language case turns out to carry a
  language beyond its group name (possible — upstream only asserted
  containment there too), that case surfaces as a failure and the group's
  tier is revisited by amending this ADR, not by silently weakening it.
- The language implementation item is unblocked; its design was never in
  question (ISO-639 lookup with alternates, per-language token tables with
  case-sensitive exceptions, subtitle-run suppressor, neighbouring-token
  title guard, German `DL`/`ML` ⇒ `ORIGINAL`/`ORIGINAL+ENGLISH` rules).
