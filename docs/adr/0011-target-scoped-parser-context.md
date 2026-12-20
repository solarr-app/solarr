# ADR-0011: parser context is scoped to one library target

- Status: accepted and implemented
- Date: 2026-08-18 (accepted), 2026-08-19 (implemented)
- Scope: `packages/parser/` public interface and the Phase 1 parser-consumer
  seam; supersedes ADR-0010 Decision 3 and its `ParseHints` ranking details

## Context

Sonarr and Radarr do not parse in a vacuum. Each application already knows
whether it is considering a release for a particular series or movie, so its
otherwise lexical parser receives implicit library context from the
application around it. Solarr combines those applications. Its neutral parser
must remain honest about ambiguity, but its library-backed workflows still
need an explicit way to supply the context the separate applications get for
free.

ADR-0010 made `ParseHints(known_titles, anime)` global to one parse call. That
shape loses an important ownership boundary:

- `known_titles` can contain names belonging to unrelated library targets. A
  shorter target can then add or rank an interpretation while the caller is
  evaluating a longer, different target.
- `anime` applies one numbering preference to every candidate, although that
  preference belongs to a particular library target and may conflict with
  another plausible target's policy.
- there is consequently no honest single contextual primary when two targets
  give the same release different title anchors or numbering preferences.

Removing context altogether is not sufficient. In
`[Group] 3x3 Eyes - 01 [720p].mkv`, the neutral grammar can consume `3x3` as a
season/episode marker before a downstream library matcher ever sees the title.
An application-only resolver cannot recover the absolute-episode reading
without duplicating parser internals. Title anchoring therefore belongs inside
`solarr-parser`, while title identity and numbering policy remain externally
owned library facts.

## Decision 1: one context describes one target

Replace `ParseHints` before 0.1 with these public immutable values:

```python
class InterpretationShape(StrEnum):
    UNNUMBERED = "unnumbered"
    SEASON_EPISODE = "season-episode"
    ABSOLUTE_EPISODE = "absolute-episode"
    DATED_EPISODE = "dated-episode"


@dataclass(frozen=True, slots=True)
class TitleContext:
    title: str
    aliases: tuple[str, ...] = ()
    preferred_shape: InterpretationShape | None = None
```

`title` and every value in `aliases` are names for the same library target.
The caller must not use `aliases` as a bag of independently plausible library
entries. The target's database ID, media kind, seasons, and other catalog
metadata do not enter the parser interface.

All four ambiguity-aware entry points accept the same keyword-only context:

```python
def parse_candidates(
    release_title: str,
    *,
    context: TitleContext | None = None,
) -> tuple[ParsedRelease, ...]: ...


def parse(
    release_title: str,
    *,
    context: TitleContext | None = None,
) -> ParsedRelease | None: ...


def parse_path_candidates(
    path: str,
    *,
    context: TitleContext | None = None,
) -> tuple[ParsedRelease, ...]: ...


def parse_path(
    path: str,
    *,
    context: TitleContext | None = None,
) -> ParsedRelease | None: ...
```

The context parameter is keyword-only because it changes interpretation, not
the identity of the input. There is no compatibility shim for `ParseHints`:
the package is still `0.1.0.dev0`, so retaining two context models would create
ambiguity before a stable release in order to preserve an unpublished API.

## Decision 2: shape is lexical structure, not media kind

`preferred_shape` describes which structure the target expects the release
name to state:

- `UNNUMBERED`: no `Episodes` facet;
- `SEASON_EPISODE`: season/episode or season-pack fields;
- `ABSOLUTE_EPISODE`: absolute or special-absolute episode fields; and
- `DATED_EPISODE`: an episode air date.

These are predicates over a `ParsedRelease`, not disjoint result types. One
interpretation may satisfy more than one predicate when the release genuinely
states more than one numbering form.

The shape says neither "TV" nor "movie". A movie target will commonly prefer
`UNNUMBERED`, and a series may prefer any of the four shapes, including
unnumbered specials. The parser uses the preference only to rank structurally
justified interpretations for the contextual title. It never emits a media
kind and never decides which application module owns the release.

## Decision 3: neutral and target-scoped workflows stay distinct

Neutral discovery passes no context. Its candidate membership, ordering, and
primary interpretation remain exactly the ADR-0010 compatibility result.

A library-backed caller evaluates one plausible target at a time. If several
targets may match, it makes independent contextual calls and keeps the target
association outside the parser:

```python
for media_module in media_type_modules:
    for target in media_module.possible_targets(release_name):
        context = media_module.parser_context(target)
        for interpretation in parse_candidates(release_name, context=context):
            if (claim := media_module.claim(target, interpretation)) is not None:
                claims.append(claim)
```

There is deliberately no globally ranked tuple across target contexts. A
primary interpretation exists within the neutral view or one target's view;
comparing two targets is application matching policy, not release parsing.
Core only coordinates target/interpretation pairs and claims. It does not
branch on TV, movie, anime, or numbering shape.

If a workflow has no plausible target yet, it uses source provenance, the raw
name, and neutral parsing evidence to discover targets. It may then parse again
with each target's context. Correct ownership is preferred over prematurely
exposing a multi-target parser protocol.

## Decision 4: context is monotonic and local

ADR-0010's candidate contract remains in force, with these refinements:

- omitting `context` and passing `context=None` are identical;
- a context whose title group does not match is identical to neutral parsing;
- context may add a title-anchored interpretation or change ordering, but may
  never remove an interpretation available from neutral parsing;
- title and alias matching is case-insensitive and separator-insensitive at
  token boundaries;
- blank aliases and normalized duplicates are ignored, and alias tuple order
  has no effect;
- source spelling remains in `ParsedRelease`; caller metadata does not replace
  text parsed from the release name; and
- a shape preference affects only interpretations anchored to this context's
  title group. It cannot promote an unrelated neutral candidate.

> Amended 2026-10-11: an anchor is the *whole* title, never a prefix
> of it. The context title is protected only where the release name starts
> with it, and a title-anchored reading is added only when that reading's own
> parsed title (or one of its stated titles) has the anchor's clean key: a
> numbered reading whose title runs past the span, and a title-only reading
> whose anchor is followed by more title words, rather than the end of the
> name, its container extension, a bracketed block, the release group or a
> quality/technical token, with only release tags in between (edition,
> language, HDR/DV, audio, streaming-service and scene tags, reusing the
> parser's existing vocabularies; a year is not a tag, so `Blade Runner 2049
> 2017` gives no `Blade Runner` reading), are not proposed. Under the context `Primal`,
> `Primal Survivor S01E03 …` therefore reads only as `Primal Survivor`, and
> under `Alien`, `Alien Romulus 1080p …` gives no `Alien` reading. This
> mirrors upstream, which binds a release to a series by exact clean-title
> equality (`SeriesRepository.FindByTitle`: `s.CleanTitle == cleanTitle`;
> `ParsingService.FindSeries` compares the parsed title's `CleanSeriesTitle()`
> with the searched series' `CleanTitle` before any id match), never by
> prefix. Aliases anchor exactly as the canonical title does. Cases live in
> `packages/parser/tests/regressions/context_anchor_whole_title.yaml`.
>
> Trade-off, accepted: a country suffix is part of the title too. A target
> titled `The Office` with no alias no longer claims `The Office US S05E01`.
> Before this amendment it did, and it bound the release to whichever
> `The Office` asked, the UK show included, which was wrong. Upstream gets
> this right only because the TVDB clean title or a scene alias carries the
> country (`The Office (US)`). There is deliberately no country-token
> exception in the parser: country names belong to the target as aliases,
> which the media-type module supplies.

> Amended 2026-10-11: the title-only walk above ends the title only
> on unambiguous release evidence. Three refinements:
>
> - A bare `web`, `dual`, `dvd`, `remux`, `cam` or `pal` is an ordinary title
>   word too (`Dark Web`, `Dual Survival`). It is skipped as a tag and never
>   ends the title, so a title word after it refutes the anchor: under
>   `Dark`, `Dark.Web.Cicada.3301.2021 …` and `Dark.DVD.Man …` give no `Dark`
>   reading, while `Dark.WEB.1080p` and `Dark.BluRay.Remux` still anchor.
>   Compound forms (`WEB-DL`, `WEB.DL`, `WEBRip`, `DVDRip`, `DUAL-Audio`)
>   stay terminators. Upstream titles end at a year or numbering, never at
>   these words. Before only the group or the end of the name, a bare DVD,
>   DVD-R, CAM, Remux or PAL is release evidence (`Title.DVD-GRP`,
>   `Title.Cam.mkv`, `Title.WEB.Remux-GRP` anchor): Radarr's
>   `QualityParser.SourceRegex` reads `DVD`, `DVD-R` and `CAM` as a source
>   unconditionally and `RemuxRegex` a separated `Remux`; PAL is Solarr's own
>   DVD marker (upstream has none). A bare WEB or DUAL is not evidence:
>   upstream reads WEB as WEB-DL only beside a codec, resolution or service
>   and has no DUAL source. Known non-anchors, accepted: `Title.WEB-GRP`,
>   `Title.WEB [GRP]` and `Title.WEB.Dual-GRP` give no `Title` reading.
>   Known residual, matching upstream: `Dark.Web.2160p-GRP` still claims
>   `Dark`, as upstream reads `WEB` before a resolution as WEB-DL.
> - A language tag is a full language name or an established scene marker,
>   never any ISO-639 code: the abbreviations upstream's
>   `LanguageParser.LanguageRegex` takes (`eng`, `ita`, `ger`, `rus`, `esp`,
>   `truefrench`, `vff`, …) and its case-sensitive two-letter markers in
>   capitals only (`EN`, `DE`, `FR`, `PL`, …). Under `Black`,
>   `Black.Ice.1080p …` (`ice` is Icelandic's ISO code) gives no `Black`
>   reading, nor do `Black.Dan …`, `Black.Mar …` or `Black.NL …` (neither
>   upstream parser has an `NL` or `Nordic` marker); `Black.ITA.1080p` and
>   `Show.German.DL.1080p` still anchor.
> - The release group is not evidence on its own: a release tag must come
>   before it. `X-Men.mkv` under `X` and `Alien-GRP` under `Alien` give no
>   anchored reading (the latter reversed an earlier case); `X.1080p-GRP` and
>   `Alien XviD-GRP` still do. A name that is the title and nothing else
>   (`Heat.mkv`, which manual import matches) still anchors, unless only a
>   bare word from the first bullet follows (`Dark Web.mkv`).
>
> Recorded as intended, not a regression: since context titles anchor longer titles,
> `Lost Ita Eng S01E01`
> reads only as the title `Lost Ita Eng` under the context `Lost`. Words
> before the numbering are the parsed title, and upstream binds by exact
> clean-title equality (`lostitaeng` is not `lost`); language words after the
> numbering (`Lost.S01E01.ITA.ENG`) remain tags. Cases live in
> `packages/parser/tests/regressions/context_anchor_release_evidence.yaml`.
>
> Amended 2026-10-11: the TV module supplies that country alias.
> Upstream never derives one: `Parser.CleanSeriesTitle` only lowercases and
> strips articles and non-word characters (`NormalizeRegex`), so
> `The Office (US)` and `The Office US` share the clean title `theofficeus`,
> and the series carries the country only because Skyhook's TVDB title or a
> scene mapping spells it. A provider such as TVmaze names both shows
> `The Office`. The metadata contract therefore carries the origin country
> (`MetadataResult.original_country`, ISO 3166-1 alpha-2, empty when
> unstated): TVmaze reads `network.country.code`, else `webChannel.country`;
> TVDB maps `originalCountry` (alpha-3) through the full ISO 3166-1 table,
> and its English or original-language aliases already arrive as alternate
> titles. The series stores the code in
> `tv_targets.original_country` (one short nullable column, migration 0031),
> learned on add and on every catalog refresh. The store keeps the held
> value whenever a replacement states none (a refresh without a country, a
> native-API or CLI edit, a compat re-import), so that rule has one home in
> `LibraryStore._replace_tv`. No backfill is
> possible: no stored metadata document recorded the country before, so an
> existing series gains its alias on its next refresh.
>
> The alias is derived when the module indexes its bindings, never stored:
> `Title (CC)`, with `GB` spelled `UK` as TVDB and scene names do, one
> binding that matches every spelling (`The Office US`, `The.Office.US`,
> `The Office (US)`). It is skipped when the title already ends with the
> country, when another binding of the series holds it, or when any series
> in the module holds it as a real title or alias: a derived title never
> takes a match from a real one (`Made` from India would otherwise bind
> `Made.In.S01E01` beside the series `Made In`). It is passed to the
> parser context but not used as an indexer search term (ADR-0054 fan-out).
> A series with no country is unchanged.
>
> Bracketed titles need one more rule. The parser states `The Office (US)`
> with the parts `The Office` and `US` (upstream's `TitleComponentsRegex`), so
> the UK `The Office` would still claim it through a part. Upstream's
> `ParsingService.FindSeries` tries `SeriesTitle` with `FindByTitle` first
> and `GetSeriesByAllTitles` only when that finds nothing; so a TV
> interpretation whose whole title (any of its script keys) is bound by
> another series in the module, and by none of this series' bindings, is not
> claimed through a part. Cases live in `tests/test_media_claims.py`.

Within one target view, ranking is relational rather than a public score:

1. an exact normalized match to the contextual title or one of its aliases;
2. compatibility with that target's preferred interpretation shape;
3. the neutral ADR-0010 primary, preserving compatibility; and
4. a canonical ordering of public `ParsedRelease` field values.

Title evidence precedes shape preference because identity is more specific
than numbering policy. Remaining proposal provenance and ranking weights stay
private.

Malformed release-name strings retain the parser's total no-raise contract.
Invalid caller configuration, such as a blank canonical title or a value
outside the typed shape enum, is a programming error and may raise
`ValueError` or ordinary `TypeError`.

## Decision 5: ownership is split at the interpretation seam

The application media-type module owns catalog lookup, target identity,
aliases, scene-number mappings, and the policy that selects a preferred
interpretation shape. It projects only the small immutable `TitleContext` into
the parser.

The parser owns applying a title anchor to release grammar: protected source
spans, proposal generation, `ParsedRelease` assembly, structural
deduplication, and target-local ranking. This responsibility cannot move to
the application without duplicating grammar or losing numeric-shaped titles.

The same media-type module that created the context evaluates the returned
interpretations and makes library claims. The parser never imports the
application, consults storage, or performs IO. This is a pure in-process value
boundary, not a port or adapter.

## Rejected and deferred alternatives

1. **Keep global `ParseHints(known_titles, anime)`.** It cannot associate a
   numbering preference with one title and permits unrelated title anchors to
   affect one another.
2. **Use `is_tv`, `is_movie`, or media-specific parse functions.** These encode
   a claim as parser input, cannot represent all numbering conventions, and
   reintroduce the branch the facet/candidate model was designed to avoid.
3. **Move all contextual resolution into the application.** This cannot
   recover numeric title spans such as `3x3 Eyes` after neutral grammar has
   consumed them, unless parser logic is duplicated outside the package.
4. **Pass several target contexts in one call.** An honest result would need
   independent candidate views per target rather than one ranked tuple. No
   current consumer justifies that wider protocol.
5. **Expose a public two-stage `ReleaseAnalysis`.** Separating lexical analysis
   from target-specific interpretation could avoid repeated work when many
   targets are evaluated. It also exposes a new long-lived intermediate model.
   Defer it until Phase 1 demonstrates a real reuse or performance need.
6. **Inject callbacks, repositories, or matcher ports into the parser.** They
   would add IO-shaped coupling to a deterministic, dependency-free package
   for information that fits in an immutable value.

## Consequences and acceptance gates

- ADR-0010's homogeneous candidate model, primary projections, path seam,
  deduplication, and neutral compatibility contract remain accepted.
- ADR-0010 Decision 3 and every `ParseHints(known_titles, anime)` interface
  statement are superseded by this ADR.
- The parser gains necessary library context without gaining library identity
  or media classification.
- Multi-target callers do more than one pure parse. That cost is accepted until
  measurement justifies a prepared-analysis interface.
- Implementation must replace `ParseHints` across code, tests, exports, and
  user documentation before any stable parser release. ADR-0012 separately
  defers when public publication occurs.
- Contract tests must cover target isolation, overlapping titles, every shape,
  shape/title locality, monotonic candidates, `3x3 Eyes`, neutral compatibility,
  path parity, alias order independence, and invalid contexts.
- The full corpus must remain unchanged for neutral `parse()` and
  `parse_path()`; strict basedpyright and repository Ruff checks remain green.
- A Phase 1 tracer-bullet consumer must exercise neutral discovery, one movie
  target, one conventional episode target, and one absolute-numbered target
  before a multi-target or two-stage parser API is reconsidered.
