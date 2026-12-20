# Parser divergences from upstream Sonarr/Radarr

This is the account of every
place `solarr-parser` does not behave like the upstream C# parsers it was
seeded from, plus the places it is not *inconsistent* with upstream but is
inconsistent with itself.

Measured against the corpus at `packages/parser/tests/corpus/` (2,586 extracted
cases, Sonarr `fe09a688954a0d0159a5043d8c303a08fabe274a`, Radarr
`ca451608dc60c6cec754aba8d96bfa30e9468ed5`), state of 2026-08-17:

```
category           passed    total     rate
absolute              218      218  100.0%
crap                   51       51  100.0%
episodes              381      382   99.7%
language              487      487  100.0%
movie                 145      152   95.4%
normalization          86       86  100.0%
path                   28       28  100.0%
quality               633      634   99.8%
release_group         364      364  100.0%
scene                  30       30  100.0%
title                  75       75  100.0%
------------------------------------------
all                  2498     2507   99.6%

corpus accounting: 2586 = 2507 mapped + 0 deferred + 79 out-of-scope
```

**Update 2026-08-17 (fix-everything session):** D-3 is resolved by ADR-0003
(adapter-boundary translation; the seven cases now pass) and D-2 is registered
as a `KnownDivergence` per ADR-0008 (strict-xfail; the upstream report stays
the follow-up). The suite is now 2,505/2,507 passing with the two
contradiction cases (D-1, D-2) as the only non-passing entries, both
strict-xfailed. The per-entry text below keeps the original analysis; the
Status lines are amended in place.

**Update 2026-10-18 (corpus refresh):** re-extracted at Sonarr
`2b39049ee6e16e1b326792009ea4b985e29adf48` / Radarr
`62c6addd04969f02cdaa2490c7608e792ecfa9de`: 2,650 cases = 2,551 mapped + 18
deferred + 81 out-of-scope, 2,549/2,551 passing. D-1 and D-2 are unchanged and
still the only non-passing mapped cases (upstream kept both expectations). The
18 deferred cases are `ParseSeasonTitle` season-title packs (need series-level
scene mappings). The two new out-of-scope cases are upstream's 14-day daily
future-date limit: date plausibility is an application rejection (ADR-0001
Decision 6 amendment).

**Update 2026-11-11 (season-title packs):** the 18 deferred cases are mapped
and pass: `parse_season_title` mirrors upstream's `ParseSeasonTitle`, and the
TV module resolves its title through season-scoped aliases. Accounting is
2,650 cases = 2,569 mapped + 0 deferred + 81 out-of-scope, 2,567/2,569
passing. One deliberate difference: upstream refuses a season-title reading only
for `special|ova|ovd|ncop|nced`; Solarr also refuses the other extras a batch
ships (`Movie`, `SP01`, `NCED01`, `PV`, `Menu`, `Recap`, `Extras`, `Bonus`,
`Vol. 1`), which upstream would claim as the whole season.

**Every non-passing mapped case is in this document** (D-1, D-2). There is no
unexplained residue: the ≥99% exit bar is met, and the remainder is enumerated
below rather than estimated.

The buckets are ordered by how much they should worry a consumer:

1. [Corpus self-contradictions](#1-corpus-self-contradictions) — no
   implementation can satisfy the corpus; we picked a side.
2. [Representation mismatches](#2-representation-mismatches) — same reading of
   the release name, different type for "absent".
3. [Deliberate behavioural divergences](#3-deliberate-behavioural-divergences)
   — we read a name differently from upstream, on purpose.
4. [API-shape divergences](#4-api-shape-divergences) — same answers, different
   surface.
5. [Out of scope](#5-out-of-scope) — upstream tests we do not attempt.
6. [Our own gaps and resolved follow-ups](#6-our-own-gaps-and-resolved-follow-ups-not-upstream-divergences)
   — not upstream's fault; ours. Listed because a divergence document that
   only lists disagreements with someone else is marketing.

Each entry has a stable id (`D-n` / `G-n`) so status notes, ADRs, and future
issues can cite it.

---

## 1. Corpus self-contradictions

Two upstream test cases contradict *other upstream test cases* in the same
corpus. No parser can be green on both members of such a pair; being green on
one is the most that is available.

### D-1 — `<service> WEBRip` at 2160p: WebDL vs WebRip

- **Case:** `radarr/extended_quality_parser_regex::should_parse_ultrahd_from_title`
  case 006, `Into the Movie 2016 2160p Netflix WEBRip DD5 1 x264-Whatevs`.
- **Upstream expects:** Radarr `Quality` id 18 = `WEBDL2160p`.
- **We produce:** `Source.WEBRIP` + `Resolution.R2160`.
- **The contradiction:** both projects'
  `quality_parser_fixture::should_parse_webrip2160p_quality` groups pin the same
  textual pattern — a streaming-service token next to `WEBRip` — as
  `WebRip2160p`. Upstream's own id table says 18 is WEB-DL, so upstream files a
  title containing the literal string `WEBRip` as a WEB-DL in one fixture and as
  a WEBRip in another.
- **Our side:** the textually honest one. `WEBRip` means WEBRip.
- **Status:** one of two entries in `divergent_cases` (`packages/parser/tests/corpus_expectations.yaml`); the harness
  marks it `xfail(strict=True)` in both normal and `--corpus-strict` mode, so if
  it ever starts passing (i.e. the webrip groups broke, or this analysis was
  wrong) the suite fails loudly. Recorded as **ADR-0005**, which is also where
  the per-case registry primitive is specified.

### D-2 — Korean daily date `251019`

- **Case:** `sonarr/mini_series_episode_parser_fixture::should_parse_korean_series_episode`
  case 004, `백번의 추억.E12.251019.1080p-F1RST`.
- **Upstream expects:** air date `2025-01-19`.
- **We produce:** `2025-10-19`.
- **The contradiction:** the six sibling cases in the same group pin the plain
  `YYMMDD` reading (`251015` → `2025-10-15`, `251016` → `2025-10-16`). Reading
  `251019` as `2025-01-19` requires `YYMMDD` to become `YYMDD` for exactly one
  case. The corpus disagrees with itself, not with the parser.
- **Our side:** the generic `YYMMDD` reading its six siblings share.
- **Status (amended 2026-08-17):** registered in `divergent_cases` (`packages/parser/tests/corpus_expectations.yaml`)
  per **ADR-0008** (strict-xfail, same mechanism as D-1), so the exit gate is a
  hard assertion over every non-contradictory case. **Action item unchanged:
  report to Sonarr.** If upstream fixes the fixture, the next corpus
  re-extraction drops the entry; if upstream defends the value, ADR-0008 gets
  amended with their reasoning.

## 2. Representation mismatches

Same reading of the release name, different type for "this field is absent".
These are the cost of ADR-0001 choosing `| None` over upstream's sentinel
values, and are consumer-visible.

### D-3 — `year: 0` vs `year: None` (7 cases, **resolved by ADR-0003**)

- **Cases:** the seven `radarr/parser_fixture::should_parse_german_movie`
  failures (016–022) — `Der.Movie.Eine.Unerwartete.Reise.Extended.German…`,
  `Movie.Weg.des.Kriegers.EXTENDED.German…`, both `Die.Unfassbaren…`,
  `Passengers.German.DL…`, `Das.A.Team.Der.Film.Extended.Cut.German…`,
  `Cars.2.German.DL…`.
- **Nature:** title and edition match the fixture exactly on all seven. Only the
  year assertion fails. Upstream's `ParsedMovieInfo.Year` is a non-nullable
  `int` whose `0` means "no year"; ADR-0001 gives `ParsedRelease.year` the type
  `int | None` and spells absent as `None`.
- **Why we do not just emit 0:** other groups depend on the distinction —
  `_series_title_info` asserts `None` when the fixture records no year. Emitting
  `0` would put two different absent-values in one published field.
- **Status (amended 2026-08-17): resolved by ADR-0003.** The translation lives
  at the harness boundary as the status notes recommended — `_german_movie` folds the
  expected side (`case["year"] or None`), joining the `edition or None`
  precedent already in the same adapter. The same ADR covers `hash: ''` vs
  `release_hash: None` (and the `_release_hash` helper was fixed to stop
  returning `""` on the anime path). All seven cases pass.

### D-4 — season/episode `0` vs empty tuple

Upstream models "no season" and "no episode" as the integer `0`.
`Episodes.seasons` / `Episodes.numbers` are tuples, and absent is `()`. The
harness bridges this with `corpus_map._first()`, which reads an empty tuple as
`0`. No case fails on it; it is listed because a consumer porting upstream code
that tests `if (info.SeasonNumber == 0)` must instead test the tuple.

### D-5 — `parse_subtitle_info` is partial, upstream's is total

Upstream's `ParseSubtitleLanguageInformation` always returns a non-null object
and represents "found nothing" as `Language.Unknown` + empty tags + null title.
Ours returns `SubtitleInfo | None`, where `None` means "this filename is not a
subtitle at all".

The two are reconciled by a bracket test: a filename with no language token but
*with* a bracket group (`Name (2020) - S01E20 - [AAC 2.0].ass`) is
release-name-shaped, so it is a "found nothing" case and returns
`SubtitleInfo(UNKNOWN, None, ())`; a bare `Series Title - S01E01 - Pilot.sub`
returns `None`. Both behaviours are corpus-pinned
(`should_not_parse_false_title` and `should_parse_subtitle_language_unknown`
respectively), so the *corpus* is green — but the return type is still narrower
than upstream's and a caller must handle `None`.

(2026-08-17: `SubtitleInfo.language` itself narrowed from `Language | None` to
`Language` defaulting to `UNKNOWN` — the field never carried `None` in
practice, and one spelling of "absent" per field is the package rule.)

### D-6 — Radarr wrong-language-in-title: `English` vs `Unknown`

`radarr/parser_fixture::should_not_parse_wrong_language_in_title` expects
`Language.English`. Upstream's English there is a **movie-path application
default** applied after parsing, not something the parser read from the name;
`parse_languages` on those titles legitimately finds nothing. The adapter maps
the group to exact `{UNKNOWN}` (ADR-0002). Consumers that want upstream's
default-to-English behaviour must apply it themselves — the parser reports what
the name says, and silence is `UNKNOWN`.

### D-7 — language assertions are containment, not equality

Not a behavioural divergence but a corpus-reading one worth stating, since it
changes what "green" means for 487 cases: upstream's language tests assert
`Languages.Contains(x)`, not set equality, and six release names appear in 2–3
groups with different expected sets — equality is unsatisfiable by any
implementation. ADR-0002 splits the harness into containment tiers, keeping
equality only where the corpus genuinely pins a full set
(`should_parse_language_unknown`, explicit multi-language groups, and the
`Count == 1` original-title groups). Fixtures untouched.

### D-8 — `Resolution.R540` is never produced

Both upstreams fold 540p into the 480p tier (and 1440p into 1080p), and the
corpus pins that. `Resolution.R540` remains in the published enum — ADR-0001
makes it API and removing it would break consumers who want to express the
distinction — but `parse_quality` will not return it. `1440` has no enum member
at all.

## 3. Deliberate behavioural divergences

Places where we read a release name differently from upstream because the
corpus shows upstream's rule is wrong, and no corpus case defends it.

### D-9 — acronym joining in dotted movie titles

`The.Movie.from.U.N.C.L.E.2015` → `The Movie from U.N.C.L.E.` and
`World.Movie.Z.2.EXTENDED` → `World Movie Z 2`. A single-letter dotted part
belongs to an acronym when it follows one *or* when the next part is also a
single letter. Upstream's simpler rule gets the second name wrong. Both are
corpus-pinned, so upstream's own corpus contains the counter-example to
upstream's rule.

### D-10 — scene-language title cuts without a hardcoded exception list

A German/French scene marker cuts the movie title at the marker, but **only
when a release tag follows it**. That single condition keeps
`The.French.Movie.2013` and `The.Good.German.2006` intact — names where the
language word is part of the title — which upstream handles with hardcoded
title exceptions. Same answers on the corpus, no exception table to maintain.

### D-11 — `release_title` drops a trailing container extension

`ParsedRelease.release_title` strips a trailing *container* extension
(upstream's `RemoveFileExtension`), for `parse()` as well as `parse_path()`.
Quality still sees the full name, so extension-derived quality detection
(`Detection.EXTENSION`) is unaffected. ADR-0006 Decision 3. No corpus group
asserted the field before path parsing landed, so this is a choice, not a
constraint.

### D-12 — upstream's variable-length lookbehind, re-expressed

`_release_group.py` is a faithful port of upstream `ReleaseGroupParser.cs` at
the pinned commits (both projects' exception lists merged into one table). .NET
regex allows variable-length lookbehind and Python's `re` does not, so the
corresponding rule is an explicit left-to-right dash scan, longest reading
first — see the module docstring. **Behaviourally equivalent on all 364 corpus
cases**; noted only because someone diffing the two sources will not find the
regex.

### D-17 — an anime season ordinal after a context-proven title is a season

`[Erai-raws] Black Clover 2nd Season - 02` parsed under
`TitleContext("Black Clover")` adds a reading titled `Black Clover` with season
2 and absolute 2. Upstream's parser has no ordinal-season rule: it
keeps `Series 2nd Season` as the series title (pinned by
`sonarr/unicode_release_parser_fixture`) and reaches season 2 only through a
scene mapping for that whole title, after which `GetAnimeEpisodes` reads the
number as that season's episode. Solarr has no scene-mapping service, so the
ordinal is read where the caller has proven the title in front of it, the same
seam ADR-0011 opened for numeric titles. Neutral parsing, and a context whose
title already includes the ordinal, keep upstream's answer, so no corpus case
changes. Only a correct English suffix counts (`2nd`, `12th`, `21st`; not
`2th`). Pinned by `packages/parser/tests/test_regressions.py`
(`packages/parser/tests/regressions/anime_season_ordinal.yaml`).

The app side (`TvModule`, `src/solarr/media/tv.py`) follows upstream:

- **Exact title first.** A longer stated title bound in the library (`Black
  Clover 2nd Season` as its own series, or as an alias of another series or of
  this one) wins over this prefix reading.
- **Lookup order.** A season-scoped alias or a parsed season above 1 reads
  the number as that season's episode, then as an absolute number.
- **Trade-offs:**
  - An alias season is the TVDB season, not upstream's scene season. So where
    a later season continues the absolute count (season 2 holding absolute
    13–36) and no scene numbering is held for it (ADR-0077, ADR-0080),
    `Alias - 13` is S02E13, as upstream reads it without XEM, not S02E01.
  - An alias may also state the scene season its releases count from. A stated season R
    reads as `season + R - scene season`, and one
    below the scene season is not matched, as upstream's
    `ParsingService.Map` and `SceneMappingService` read such a mapping
    (v4.0.19.2979). Two departures: a name stating no season (`Alias - 05`,
    a season-title pack) is still the alias season's, where upstream matches
    no mapping; and the season reached is a TVDB season, so scene numbers
    that land outside it are a miss. A scene season without a TVDB season is
    refused, and the Sonarr import keeps such a title as series-wide.
  - One title may stand for several seasons, one entry each. A
    stated season is read by the entry with the highest release season at or
    below it. A name stating no season does not say which entry it means, so
    its numbers are looked up series-wide, as upstream does with no mapping,
    and a pack named only by the title is not matched. A title both for the
    whole series and for a season, or twice for one release season, is
    refused; the Sonarr import keeps the season entries, or the first for a
    release season, and reports the rest.
  - Upstream applies this order only to scene sources, not to files already
    in the series folder. Solarr has no rescan that resolves existing library
    files, so manual import treats every scanned file as incoming. That
    includes a file inside the series' own library folder, where upstream
    would read the number as absolute.

A season token reads the same way: `[Almighty] Jujutsu Kaisen S3 -
07` under `TitleContext("Jujutsu Kaisen")` adds `Jujutsu Kaisen`, season 3,
absolute 7. Upstream keeps `Some Anime Show S3` as the title
(`sonarr/absolute_episode_number_parser_fixture`) and needs a scene mapping
for it. Neutral parsing of a `[Group] Title S3 - 07` name now gives only that
absolute reading, as upstream's first-match order does. Before, the
season-pack rule also read it as seasons 3–7. Pinned by
`packages/parser/tests/test_regressions.py`
(`packages/parser/tests/regressions/anime_season_dash_absolute.yaml`).

## 4. API-shape divergences

Same answers, different surface. All are ADR-recorded public-API decisions.

### D-13 — `parse()` returns `ParsedRelease | None` and never raises

There is no exception path at all. Unparseable input, junk input
(`_is_crap`), and empty input all return `None`. The
`_defer_unimplemented_shape` scaffolding that once raised `NotImplementedError`
for not-yet-implemented shapes was deleted in full; no branch was load-bearing.

### D-14 — one flat result type, no media-kind discriminator

ADR-0001: `ParsedRelease` is flat shared fields plus an optional `Episodes`
facet, rather than upstream's separate `ParsedEpisodeInfo` / `ParsedMovieInfo`.
The facet records numbering facts, not media identity: an unnumbered release
may still belong to a series target. A media-type module evaluates each
interpretation against a target and makes the claim it understands; core only
coordinates those claims. Neither layer infers TV versus movie from an
`episodes` type test or a kind field. This is the parser-side expression of
PLAN.md §4.2's "no `if is_tv:` in core".

### D-15 — public functions upstream does not expose as such

Upstream reaches these through internal static methods or not at all. Each is
release-name knowledge only — pure, no IO:

| Function | ADR | Why it is public |
|---|---|---|
| `parse_series_name(name) -> str` | 0004 | upstream's `ParseSeriesName` is a *different entry point* from `ParseTitle`, with a clean-the-raw-name fallback `parse()` cannot provide without breaking the 51-case crap group |
| `parse_path(path, *, context=None)` | 0006, 0011 | folder context contributes named facts (a season number; one member of a published absolute-number batch), never text — Phase 1's import pipeline is the first caller |
| `parse_candidates` / `parse_path_candidates` | 0010 | preserve homogeneous release interpretations for library-backed media-type claims while the original functions remain primary-result projections |
| `parse_scene_name` / `is_scene_name` | 0007 | scene-ness is *how a name is spelled*, which `parse()` deliberately erases |
| `is_possible_special_episode(title)` | 0007 | kept a function, not a `ParsedRelease` field: meaningless on a movie parse |
| `parse_quality`, `parse_languages`, `parse_release_group`, `normalize_title`, `normalize_episode_title`, `normalize_imdb_id`, `parse_subtitle_info` | 0001 | the companion seams; each is independently useful and independently testable |

### D-16 — no IO, therefore no scene exceptions, XEM, or absolute→season conversion

Medusa's `NameParser.parse()` resolves the parsed title against the user's
series list and converts absolute numbers through XEM and the indexer *in the
same call*, rejecting the parse outright if no series matched. We do none of
that and never will: `solarr_parser` takes no IO and has no dependencies. Alias
resolution and absolute→season/episode conversion are Phase 1 application
concerns. An alias store must key on `normalize_title(alias)`, and an alias can
carry a season: seasonal anime is released under per-season titles.

ADRs 0010–0011 make caller context operational without adding IO: one target's
`TitleContext` protects source spans and ranks that target's candidates, while
absolute-to-season conversion and alias-store refresh remain Phase 1
application concerns. (An interim `ParseHints.known_titles` implementation of
the same seam went live briefly and is superseded by `TitleContext` —
ADR-0019.)

## 5. Out of scope

79 extracted cases are registered `out_of_scope` in `packages/parser/tests/corpus_expectations.yaml` and
excluded from the pass-rate denominator. They are not failures and not
divergences; they are upstream tests that do not test release-name parsing.

| Cases | Group(s) | Reason |
|---|---|---|
| 75 | `radarr/slug_parser_fixture` (9 groups) | file-organizer slug generation, not release parsing |
| 4 | both projects' `crap_parser_fixture::should_not_parse_random` | input is a random string generated upstream from a length — not data-reproducible in a language-neutral fixture |

The slug work is a Phase 1 renaming concern and will get its own implementation
in the app, not in the parser.

## 6. Our own gaps and resolved follow-ups (not upstream divergences)

These findings are not upstream divergences. All were green on the corpus,
which is exactly why they needed writing down: **no corpus case asserts them.**
Closing one means writing the failing cases first — as *package* tests, since
the corpus tree is a byte-faithful extraction of upstream's fixtures and we do
not add to it. All four are now closed; their dispositions are part of the
Phase 0 audit trail.

### G-1 — `parse().release_group` disagreed with `parse_release_group()` — FIXED

As found, 2026-08-17:

```python
parse_release_group("Show.Name.S01E01.720p.HDTV.x264-GROUP")  # 'GROUP'
parse("Show.Name.S01E01.720p.HDTV.x264-GROUP").release_group  # None
```

The anime path filled `ParsedRelease.release_group`; the standard-TV path did
not, and neither did the movie path (`_movie.py` only captures a group from its
bracketed anime-prefix branch). No upstream-extracted group asserts the field
outside the anime/unicode fixtures, which is why the corpus was green.

**Fixed 2026-08-18**, cases-first: 21 release names in
`packages/parser/tests/test_release_group_field.py` pin the field across the
standard-episode, movie and anime paths plus four names that state no group, and
a third test asserts the field and the companion function can no longer disagree.
They are package tests rather than corpus fixtures — the corpus stays a
byte-faithful extraction of upstream. `api.py`'s new
`_release_group_of(raw, from_facet)` fills the field on every path: the facet's
reading wins where it has one (the anime paths capture a bracketed fansub prefix
from a shape they already recognize), otherwise the shared
`parse_release_group()` runs over the raw name. This is upstream's own
arrangement — `ParseTitle` assigns `ReleaseGroup = ParseReleaseGroup(...)` once,
for every release shape — so the field and the companion function can no longer
disagree.

### G-2 — `to` is not an absolute-number range separator — **FIXED 2026-08-18**

`[Group] Show - 01 to 02 [720p].mkv` gave title `Show - 01 to`, absolute `(2,)`.
`_episodes.py` already knew `to` for `1x01 to 10`; `_absolute.py` knew only `-`
and `~`, so the same batch release read differently depending on which spelling
it used.

Fixed as the write-up prescribed — one vocabulary in `_tokens.py`
(`RANGE_SEPARATOR_SYMBOLS`, `RANGE_SEPARATOR_WORDS`, and the two patterns built
from them), consumed by `_absolute._SPACED_RANGE_RE` and `_episodes.py`'s `to`
arm — not a second literal list. Pinned by 26 package tests in
`packages/parser/tests/test_absolute_range_separators.py`; the corpus stays
byte-identical. The pre-existing zero-padding guard (`01 - 119` is a batch,
`Series 2 - 05` is not) is what keeps the real corpus case
`Series Title - S06E13 - 5 to 9 [DVD]` — whose *episode title* is "5 to 9" —
from reading as a range, so no widening was needed to make `to` safe.

### G-3 — numeric-shaped titles are eaten by the `NxMM` marker (resolved)

Neutral parsing deliberately preserves the compatibility result: title `''`,
season 3, episode 3. ADRs 0010–0011 resolve the library-backed case:
`context=TitleContext("3x3 Eyes")` protects the title span, adds the
`3x3 Eyes` absolute-episode-1 interpretation, and ranks it first without
removing the neutral interpretation.

An interim fix (ADR-0019, then numbered 0009) shipped the same anchoring via
`ParseHints.known_titles`, writing the caller's spelling into the result; it is
superseded by ADR-0011's `TitleContext`, which never rewrites source-derived
text.

### G-4 — formatting drift (resolved)

The pre-publish review applied the accumulated formatter changes as a dedicated
repository-wide formatting pass. The independent Phase 0 qualification on
2026-08-20 reconfirmed `uv run ruff format --check` is green across all 45
checked files.

---

## Adding to this document

A new divergence is not something a session decides on its own while chasing a
green suite. The rules that produced this list:

1. **Never adjust a fixture, an adapter, or the harness to match what the
   parser produces.** A mismatch found that way is a finding, not a fix. The
   driver rejects a commit that deletes a line from
   `packages/parser/tests/corpus/`.
2. A failing case is a **candidate** divergence until an ADR says otherwise.
   Two of the last three candidates (`Language.ORIGINAL` bare-token aliases, and
   `parse_subtitle_info` returning non-null for bracketed subtitle names) turned
   out to be real parser gaps and were fixed forward in `_language.py` rather
   than registered here. Assume gap, prove divergence.
3. A case that must **permanently** fail because the corpus contradicts itself
   gets an ADR *and* an entry in `divergent_cases` (`packages/parser/tests/corpus_expectations.yaml`), which marks it
   `xfail(strict=True)` so an unexpected pass fails the suite.
   `test_divergent_cases_reference_mapped_cases` reconciles the table against
   the corpus. The case still counts in its category total — the meter keeps
   the divergence visible, the registry only stops it tripping the regression
   gate.
4. Everything else — representation, API shape, scope — is an ADR plus an entry
   in this file.

## Index

| id | Bucket | Cases affected | State |
|---|---|---|---|
| D-1 | contradiction | 1 | `xfail(strict)`, ADR-0005 |
| D-2 | contradiction | 1 | strict-xfail (ADR-0008); report upstream |
| D-3 | representation | 7 | passing; resolved by ADR-0003 |
| D-4 | representation | 0 | bridged in harness |
| D-5 | representation | 0 | corpus green, type narrower |
| D-6 | representation | 0 | ADR-0002 |
| D-7 | representation | 0 | ADR-0002 |
| D-8 | representation | 0 | enum member retained |
| D-9 | behaviour | 0 | we are correct, upstream is not |
| D-10 | behaviour | 0 | no exception table needed |
| D-11 | behaviour | 0 | ADR-0006 |
| D-12 | behaviour | 0 | equivalent re-expression |
| D-17 | behaviour | 0 | context-only (ADR-0011 seam) |
| D-13 | API | 0 | ADR-0001 |
| D-14 | API | 0 | ADR-0001 |
| D-15 | API | 0 | ADR-0001/0004/0006/0007 |
| D-16 | API | 0 | ADR-0001; the context seam (caller does the lookup) opened by ADR-0011 |
| G-1 | our gap | 21 | fixed 2026-08-18; pinned by `tests/test_release_group_field.py` |
| G-2 | our gap | 0 | fixed 2026-08-18; pinned by `tests/test_absolute_range_separators.py` |
| G-3 | our gap | 0 | resolved by ADR-0010/0011 (`TitleContext`); neutral answer unchanged |
| G-4 | our gap | 0 | resolved; formatter green at Phase 0 gate |
