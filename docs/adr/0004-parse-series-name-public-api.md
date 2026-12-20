# ADR-0004: `parse_series_name` — public series-name lookup key with raw-name fallback

- Status: accepted (implemented; the loop decides its own design questions —
  an ADR is read after the fact, not approved before the loop resumes)
- Date: 2026-08-16
- Scope: `packages/parser/` public API (new companion function);
  `packages/parser/tests/corpus_map.py` (series-name adapter); amends
  ADR-0001 Decision 4
- Numbering note: ADR-0003 is deliberately skipped — that number is
  reserved for the open `year: 0` vs `year: None` German-movie
  representation decision that the project's status notes already cited as
  "ADR-0003". Reusing the number here would orphan those references.

## Context

`sonarr/parser_fixture::should_parse_series_name` (17 cases) is the last
group of the "series title extraction" checklist item, stuck at 11/17. The
remaining 6 cases cannot be satisfied through `parse()` by any
implementation, because the group does not test `parse()` at all.

Upstream's `Parser.ParseSeriesName(title)` is a distinct entry point from
`Parser.ParseTitle(title)`:

```csharp
var parseResult = ParseTitle(title);
if (parseResult == null)
{
    return CleanSeriesTitle(title);   // fallback: clean the whole raw name
}
return parseResult.SeriesTitle.CleanSeriesTitle();
```

Our corpus adapter (`corpus_map.py::_normalized_series_name`) maps the
group onto `parse(...).normalized_title` — i.e. onto `ParseTitle` alone,
with no fallback. That works for the 11 cases where `ParseTitle` succeeds
and is unsatisfiable for the rest, in two distinct ways:

**Blocker 1 — the null fallback (5 cases).** `Bad Format`,
`The Daily Series -`, `Series Title 0`, `Series of the Day`,
`Series of the Day 2` carry no numbering marker, no air date and no year.
Upstream `ParseTitle` returns null for all five; only the
`ParseSeriesName` fallback produces `badformat` / `thedailyseries` /
`seriestitle0` / `seriesday` / `seriesday2`. Our `parse()` cannot return a
release for them: `sonarr/crap_parser_fixture::should_not_parse_crap` pins
`parse("THIS SHOULD NEVER PARSE") is None`, and that input is structurally
identical (capitalised English words, no markers, no metadata). One
function cannot return a release for one and `None` for the other.
Upstream never has to — the crap fixture asserts `ParseTitle`, this group
asserts `ParseSeriesName`. They are different functions with different
contracts.

**Blocker 2 — the expected value is itself pre-cleaned (1 case).**
`Series.911.S01.DVDRip.DD2.0.x264-DEEP` expects `series 911` — with a
space, unlike every other expectation in the group. The parser extracts
`Series 911` correctly and normalizes it to `series911`. The space
survives in the fixture because upstream's assertion cleans the *expected*
side too (`result.Should().Be(title.CleanSeriesTitle())`); every other
case in the group happens to be already-clean, so the transformation is
invisible there. The extractor recorded the pre-cleaned literal.

This is the same class of harness-boundary mismatch ADR-0002 resolved for
languages: the parser's output would be correct; the assertion shape is
wrong. Leaving the 6 cases failing poisons the pass-rate meter (ADR-0001:
"the per-category pass table is the Phase 0 progress meter") and — since
all mapped cases count against the ≥99% exit gate's ~25-case failure
budget — burns a quarter of that budget on cases that test a function we
simply had not exposed.

## Decision 1: `parse_series_name(name: str) -> str` becomes public API

Add a companion function mirroring upstream's semantics exactly:

```python
def parse_series_name(name: str) -> str:
    release = parse(name)
    if release is None or release.normalized_title is None:
        return _clean_series_title(name)  # fall back: clean the raw name
    return release.normalized_title
```

where the cleaner is the existing `api.py::_clean_series_title` (accents
folded, interior `a|an|the|and|or|of` dropped, everything but letters and
digits removed) — the same function that already produces
`normalized_title` inside `parse()`, so the two branches cannot drift
apart.

Properties:

- **Total.** Returns a string for every input, never `None`, never
  raises. That is the function's entire point: "give me the lookup key for
  this name" must work for names that are not parseable releases. This
  does not weaken ADR-0001 Decision 3 — `parse()` keeps returning `None`
  for garbage, and the crap group keeps asserting that. The fallback lives
  in `parse_series_name`, outside `parse()`.
- **Second-tier API** per ADR-0001 Decision 4: exactly the seam the corpus
  tests independently, and genuinely useful standalone — Phase 1's library
  matching needs a lookup key for arbitrary incoming names (search
  results, folder names, user queries), most of which are not
  fully-qualified release names.
- ADR-0001 Decision 4's companion-function list is amended to include it
  (amendment note added to ADR-0001 alongside this ADR).
- Until implemented, the stub raises `NotImplementedError`, same harness
  pattern as every prior companion function.

The relationship between `_clean_series_title` and the not-yet-implemented
public `normalize_title` (which `sonarr/normalize_series_title_fixture`
will pin) is deliberately **not** decided here. If the title-normalization
item finds they are the same function, it unifies them then; this ADR only
requires that `parse_series_name`'s fallback and `normalized_title` use
the same cleaner.

**Resolved 2026-11-10: they are the same function, and are now
one.** Upstream's `CleanSeriesTitle` is what both `ParseSeriesName` and the
normalization fixture call, and it keeps a common word at the end of a title
(`(?!$)` in its `NormalizeRegex`), spells `%` after a digit as `percent` and
folds `ð`. `_clean_series_title` did none of the three, so
`ParsedRelease.normalized_title` for `Series Title Of` was `seriestitle`
while `normalize_title` of that title, the key the application matches
library titles with, was `seriestitleof`. `_clean_series_title` is removed;
`normalized_title`, `parse_series_name` and title-context anchoring all use
`normalize_title`.

## Decision 2: remap the adapter, cleaning the expected side

`_normalized_series_name` in `corpus_map.py` is remapped from

```python
assert parse(title).normalized_title == expected
```

to

```python
assert parse_series_name(title) == _clean_series_title(expected)
```

Cleaning the expected side is not a weakening — it restores the assertion
upstream actually made (`result.Should().Be(title.CleanSeriesTitle())`),
per the ADR-0002 amendment to ADR-0001 Decision 6: a Mapped adapter
asserts at the strength and shape the upstream test asserted. For 16 of 17
cases the transformation is the identity; for `series 911` it repairs the
extractor's pre-cleaned literal without editing the fixture. Fixtures
remain untouched extraction output; re-extraction reconciliation is
unaffected.

Recorded in the Phase 0 divergence write-up as an **adapter translation**
(same bucket as ADR-0002's `ENGLISH` → `UNKNOWN` remap), not a parser
divergence.

## Rejected alternatives

1. **Let `parse()` return a title-only release for unparseable names**
   (no new function). Makes the crap group unsatisfiable — 51 cases
   sacrificed for 5 — and destroys `None`-means-not-a-release (ADR-0001
   Decision 3), which Phase 1's import pipeline depends on for rejecting
   junk.
2. **Reclassify the 6 cases OutOfScope by ADR.** Cheapest, but the
   OutOfScope ledger is frozen for things that are *not release parsing*
   (slug generation, random strings). These cases test a real upstream
   parser entry point that Phase 1 needs anyway; dropping them drops the
   only corpus coverage of the fallback path.
3. **Map the 6 cases to a private helper.** Adapters assert through public
   API only (ADR-0001 Decision 6 discipline); a corpus group pinned to an
   internal symbol stops meaning anything once the internals move.

## Consequences

- `should_parse_series_name` becomes satisfiable at 17/17; the "series
  title extraction" checklist item is unblocked and completable.
- Public surface grows by one function whose contract (total, never
  `None`) must stay stable once published.
- `corpus_map.py` changes: the group's adapter targets
  `parse_series_name` with expected-side cleaning; `test_adapters.py`
  gains monkeypatched coverage of the new adapter shape before
  implementation resumes (ADR-0001 Decision 6 discipline).
- `test_api.py::test_stubs_raise_not_implemented` gains
  `parse_series_name` until the implementation lands, then swaps to real
  assertions — the established stub pattern.
- No fixture edits. No `parse()` behavior change. The crap group is
  untouched.
