# solarr-parser

Release-name parser for movies and TV episodes, with a separate module for
[audiobooks](#audiobooks). Pure functions, no IO, no dependencies, no framework.

> **Status:** implemented and corpus-tested. The corpus is 2,586 cases
> extracted from the Sonarr and Radarr parser test suites; 2,505 of the 2,507
> in-scope cases pass, and the remainder plus every intentional difference
> from upstream is enumerated case-by-case in
> [`docs/divergences.md`](https://github.com/solarr-app/solarr/blob/main/docs/divergences.md).

```python
from solarr_parser import TitleContext, parse, parse_candidates

release = parse("Show.Name.S01E02.1080p.WEB-DL.DDP5.1.H.264-GROUP")
if release is None:
    ...  # not a release name

release.title  # "Show Name"
release.year  # int | None (title year)
release.quality  # Quality(source, resolution, modifier, revision, ...)
release.languages  # tuple[Language, ...] — (Language.UNKNOWN,) if none found
release.release_group  # str | None (group-only parsing: parse_release_group)
release.episodes  # Episodes facet (None for releases without TV numbering)
release.edition  # "Director's Cut" etc. (movies)
release.tmdb_id, release.imdb_id

# Whole-library intake keeps every justified interpretation. Neutral
# discovery passes no context:
candidates = parse_candidates("Series.2009.416.HDTV-LOL")

# A library-backed caller supplies one target at a time. The context can
# add/rank that target's candidates, but never remove one.
for target in library.plausible_targets(name):
    for interpretation in parse_candidates(name, context=TitleContext(target.title)):
        ...  # the module that built the context decides whether to claim it
```

There is no movie-vs-TV discriminator: shared facts are flat, TV numbering
lives in the optional self-contained `episodes` facet, movie-specific scalars
are nullable fields. Consumers claim the facts they need instead of branching
on media kind. Rationale: `docs/adr/0001-parser-public-api.md` in the repo.

Companion functions (the independently tested seams):

```python
parse(name, *, context=None) -> ParsedRelease | None
parse_candidates(name, *, context=None) -> tuple[ParsedRelease, ...]
parse_path(path, *, context=None) -> ParsedRelease | None   # folder-aware
parse_path_candidates(path, *, context=None) -> tuple[ParsedRelease, ...]
parse_season_title(name) -> ParsedRelease | None  # a season named by its title only
parse_series_name(name) -> str                # total: matching key for any name
parse_quality(title) -> Quality
parse_languages(title) -> tuple[Language, ...]
parse_release_group(title) -> str | None
parse_scene_name(title) -> str | None
is_scene_name(title) -> bool
is_possible_special_episode(title) -> bool
parse_subtitle_info(file_name) -> SubtitleInfo | None
parse_subtitle_language(file_name) -> Language | None
parse_basic_subtitle(file_name) -> SubtitleInfo     # total: trailing code and tags
normalize_title(title) -> str
normalize_episode_title(title) -> str
normalize_imdb_id(imdb_id) -> str | None
Language.from_iso639(code) -> Language | None
Language.iso639_1 -> str | None
```

All types are frozen, slotted dataclasses; `parse()` returns `None` for
garbage input and never raises on bad data. The package ships `py.typed` and
is checked with ty.

`parse()` and `parse_path()` are exactly the first candidate from their
candidate companions, or `None` when the candidate tuple is empty.

A `TitleContext` describes exactly **one** library target — its canonical
title, aliases for that same target, and an optional `preferred_shape`
(`unnumbered`, `season-episode`, `absolute-episode`, `dated-episode`). The
title anchors and ranks that target's readings, including numeric-shaped
titles the neutral grammar would otherwise consume as numbering markers
(`3x3 Eyes`); the shape ranks only readings the context already claims. Alias
order, blanks, and duplicates do not affect output, a context whose title the
name does not state parses identically to no context, and a context never
filters candidates. Callers weighing several targets parse once per target and
keep the target association outside the parser.

## Audiobooks

`solarr_parser.audiobook` reads what an audiobook release name states. It shares
nothing with `parse()` but languages, revisions and title keys, and the package root
does not export it. Know which kind of name you hold, for example by the indexer's
category: `parse()` returns `None` for many audiobook names and misreads others as an
episode or a film, so its result does not tell the kinds apart.

```python
from solarr_parser.audiobook import parse_audiobook_name

name = parse_audiobook_name("Frank.Herbert.Dune.MP3.64kbps.READ.BY.Scott.Brick-GRP")
if name is None:
    ...  # a film's, an episode's or an e-book's name

name.formats  # ("mp3",)
name.bitrates  # (64,), in kbit/s
name.narrators  # ("Scott Brick",)
name.group  # "GRP"
name.languages, name.year, name.abridged, name.runtime, name.asin, name.isbn, name.revision
[word.text for word in name.words if not word.explained]  # ["frank", "herbert", "dune"]
```

Title and author are not told apart, since a name does not say which is which.
Look the ones you know up among the unexplained words. `name_words`, `name_parts`
and `written_words` split your own text the way a name is split; `CREDIT_PHRASES`
holds the words that credit a narrator. `extract_identifiers`, `normalize_isbn`,
`ASIN_RE` and `ISBN_TAG_RE` read identifiers in any text. How good a format and
bitrate are is left to you. Rationale: `docs/adr/0095-audiobook-names-in-the-parser.md`
in the repo.

## Test corpus

Developed against a language-neutral test corpus seeded from the Sonarr and
Radarr parser test suites and grown from real-world reports. The corpus
fixtures (`tests/corpus/{sonarr,radarr}/*.yaml`) are plain YAML, usable by any project in
any language. What a fixture leaves to the upstream method name
(`tests/corpus_expectations.yaml`), Solarr's own regression cases
(`tests/regressions/`) and the parser's full output for every corpus input
(`tests/golden/candidates.jsonl`) are language-neutral too, as are the audiobook
cases (`tests/corpus/audiobook/`);
`tests/README.md` describes them.

Part of the [Solarr](https://github.com/solarr-app/solarr) monorepo;
packaged and versioned independently, and distributed from this repository
only (no PyPI release). This package never depends on the Solarr application. License:
GPL-3.0-or-later.
