# ADR-0001: solarr-parser public API — facet model, companion functions, corpus harness policy

- Status: accepted (Decision 6 amended by ADR-0002: assertion strength for
  language groups; Decision 4 amended by ADR-0004: `parse_series_name`
  added to the companion functions; Decision 4 amended again by ADR-0006:
  `parse_path` added, clearing the path-parsing deferral; Decisions 1, 3, and
  4 amended by ADR-0010: homogeneous candidate interpretations and operational
  hints; the global hint shape superseded by ADR-0011: one target-scoped
  context per parse call; Decision 6 out-of-scope ledger extended 2026-10-19)
- Date: 2026-08-13
- Scope: `packages/parser/` (the standalone `solarr-parser` package)

## Context

Phase 0 merges two upstream parsers with different vocabularies into one API.
Sonarr's `ParsedEpisodeInfo` is episode-centric (`seasonNumber`,
`episodeNumber`, `absoluteEpisodeNumber`, air dates, season packs); Radarr's
`ParsedMovieInfo` is movie-centric (`edition`, `year`, `tmdbId`, `imdbId`,
hardcoded subs). The extracted corpus (2,586 cases) tests both vocabularies
plus shared seams (quality, languages, release group, normalization,
garbage rejection).

Project hard rule: no `if is_tv:` branches may leak into core engine code.
The parser's type design is where that rule is won or lost.

## Decision 1: flat `ParsedRelease` + optional `Episodes` facet, no media-kind discriminator

> Amended by ADR-0096: `tv_parser` and `movie_parser` return a type of their own to a
> caller that knows the kind. `parse()` and `ParsedRelease` stay as described here.

One frozen dataclass carries every fact shared by movies and TV (title,
year, quality, languages, release group, hash, ids, edition, hardcoded
subs). TV numbering lives in a single optional, self-contained
`episodes: Episodes | None` facet.

There is deliberately **no** `media_kind` field and **no**
`ParsedMovie | ParsedEpisode` union:

- A release name alone cannot reliably distinguish a movie from a TV
  special or a mini-series; a discriminator would encode a guess as fact.
- A union pushes `isinstance` branches into every consumer — the exact
  branching the project forbids. With the facet model, the TV media-type
  module reads `episodes`, the movie module reads `edition`/ids, and core
  reads only shared fields.

**Honest tradeoff:** the branch is not eliminated, it is *relocated* — into
the media-type module's claim step ("does this release carry the facet I
need?"). That is one branch at a defined seam instead of N branches in
consumers. The model also admits representable-but-odd states (a release
with both `edition` and `episodes`); we accept that over the union's
exhaustiveness guarantees because the input domain itself is ambiguous.

`edition`/`tmdb_id`/`imdb_id`/`hardcoded_subs` stay flat rather than in a
"movie facet" — asymmetric with `Episodes`, deliberately: they are single
nullable scalars with obvious absent states, while TV numbering is a
cluster of interdependent fields (seasons/numbers/absolute/air-date/pack
flags) whose "present" state is meaningful as a unit.

Rejected alternatives: guessit-style dict (untyped; the corpus cannot pin
a schema); parallel media-specific `ParsedMovie`/`ParsedEpisode` result types
(forces the caller to branch). ADR-0010 later accepts homogeneous
`ParsedRelease` candidates so application media-type modules can make claims
without exposing parser provenance or a media-kind union.

## Decision 2: unified quality model

`Quality(source, resolution, modifier, revision, source_detection,
resolution_detection)` with superset enums:

- `Source`: CAM/TELESYNC/TELECINE/WORKPRINT (Radarr-only) + TV/WEBDL/
  WEBRIP/DVD/BLURAY (shared). Sonarr's `Television`/`TelevisionRaw` fold
  into `TV`; rawness is `Modifier.RAWHD`.
- `Modifier`: Radarr's modifiers + `RAWHD`/`REMUX` so Sonarr's extra
  quality tiers become source+modifier combinations, not new sources.
- `Resolution` is an `IntEnum` (ordered comparisons; `UNKNOWN = 0`).
- `Revision(version, real, is_repack)` matches both upstreams' PROPER/
  REAL/v2 semantics.
- `Detection` records whether source/resolution came from the name or the
  file extension (both upstreams track this; corpus groups test it).

## Decision 3: `parse() -> ParsedRelease | None`, never raises on bad input

> Amended by ADR-0010: `parse()` is the primary-result projection of
> `parse_candidates()`. Its return type and unhinted result remain unchanged.

`None` means "not a release name" — mirroring upstream null semantics and
the crap-corpus groups. Malformed input is data, not an exception.
`languages` is `(Language.UNKNOWN,)` when nothing is detected (upstream
parity: both upstreams emit an explicit Unknown language, and consumers
distinguish "unknown" from "not examined"). `year` is always the title
year, never a daily episode's air-date year. Numeric language IDs are an
app-side concern; the parser deals only in the `Language` enum.

## Decision 4: companion functions are public API

> Amended by ADR-0004: `parse_series_name` joins this list — the
> series-name lookup key (`parse()`, falling back to cleaning the raw
> name when it returns `None`), mirroring upstream's `ParseSeriesName`
> entry point.

> Amended by ADR-0006: `parse_path` joins this list — `parse()` for a file
> path, reading the containing folder as context.

> Amended by ADR-0010: `parse_candidates` and `parse_path_candidates` join this
> list. They return deterministic, deduplicated tuples of ordinary
> `ParsedRelease` interpretations, primary first.

`parse_quality`, `parse_languages`, `parse_subtitle_info`,
`parse_subtitle_language`, `parse_release_group`, `normalize_title`,
`normalize_episode_title`, `normalize_imdb_id`, `Language.from_iso639`.
These are exactly the seams the corpus tests independently, and each is
useful standalone. They are not internals exposed for testing; they are
the package's second-tier API.

> Amended by ADR-0011: the accepted pre-0.1 replacement for
> `ParseHints(known_titles, anime)` is one `TitleContext` per parse call. It
> carries one target's canonical title, aliases, and optional structural
> interpretation-shape preference. Context may add and rank interpretations
> but never remove a neutral interpretation. Implemented: the four
> ambiguity-aware entry points take a keyword-only `context` and no global
> hint type is exported.

## Decision 5: immutability as the purity contract

Every type is `@dataclass(frozen=True, slots=True)` with tuples, never
lists. Frozen instances are hashable, safe as dict keys and as dataclass
field defaults (`quality: Quality = Quality()` — no `default_factory`
needed). This is the mechanical enforcement of PLAN.md §4.3's "pure
functions, no IO".

`Episodes` splits `absolute_numbers: tuple[int, ...]` from
`special_absolute_numbers: tuple[float, ...]`: ordinary absolute numbering
is integral, while recap/special numbering (13.5-style) is genuinely
fractional. One float tuple would blur that and force consumers to
re-derive intent.

## Decision 6: corpus harness policy

> Amended by ADR-0002: Mapped adapters assert at the strength the upstream
> test asserted (containment where upstream asserts containment); see
> ADR-0002 for the language-group tiers.

Every `(project, fixture, group)` key must appear in the adapter registry
(`corpus_map.py`) as one of:

- **Mapped(category, adapter)** — adapter builds its expectation from the
  case dict *first*, then calls the API, then asserts. 2,336 cases.
- **Deferred(reason)** — expectation exists but is not yet testable
  through the public API (expected values embedded in upstream C# method
  bodies, path-parsing API, scene-checker predicate, Radarr quality-enum
  ids). 171 cases. Deferred cases **count against** the Phase 0 ≥99% exit
  gate's denominator: they are debt, not exclusions.
- **OutOfScope(reason)** — not release parsing at all (Radarr slug
  generation, 75; upstream-generated random strings, 4). 79 cases. This
  ledger is **frozen** as of this ADR; adding to it requires an ADR
  amendment. It is excluded from the exit-gate denominator.

> Amended 2026-10-19 (maintainer ruling): Sonarr's
> `should_not_parse_dates_beyond_future_limit` (2 cases) joins the
> out-of-scope ledger. Upstream's parser refuses an air date more than 14 days
> after today; deciding whether a release's date is plausible against the
> clock is an application-layer rejection, not parsing, and the parser stays a
> pure function of its input. The application owns that check.
>
> Since 2026-11-27 the TV module's `claim_refusal` refuses a
> release dated more than 14 days after the host's today, so automatic
> acquisition does not grab it; a person may still grab it by hand. The
> emulated Sonarr v4.0.19 parser refuses a date past tomorrow; 14 days is the
> limit later upstream chose (4cfd439cb), kept deliberately so a release a few
> days early is not lost.

A reconciliation test fails on unregistered or stale keys, so
re-extracting the corpus forces explicit triage of anything new.

While the parser is unimplemented, mapped cases are
`xfail(raises=NotImplementedError, strict=False)`: only the stubs' honest
"not written yet" is excused — an adapter bug (KeyError on a fixture key,
wrong expectation table) fails the suite immediately, and `xpassed`
silently becomes a pass as implementation progresses. `--corpus-strict`
drops the marks entirely: the exit-gate mode. `test_adapters.py`
spot-checks the adapter helpers against a monkeypatched API so the
assertions themselves are tested before the parser exists.

## Consequences

- Consumers never branch on media kind; they claim facets.
- The corpus pass-rate table (per category) is the Phase 0 progress meter.
- New corpus groups cannot land unnoticed or half-mapped.
- The union's compile-time exhaustiveness is given up; invalid facet
  combinations are possible and must be prevented by parser discipline,
  not the type system.
- Whole-library consumers can retain ambiguity without introducing a public
  media-kind discriminator; simple callers keep the original result shape.
