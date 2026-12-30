# ADR-0097: one parser per kind of name

- Status: accepted; implemented
- Date: 2026-12-30
- Scope: `solarr_parser.tv_parser` and `solarr_parser.movie_parser`, their result
  types, and which reading the application's matching uses
- Amends: [ADR-0001](0001-parser-public-api.md) Decision 1 (one result type for films
  and episodes)
- Builds on: [ADR-0010](0010-release-interpretation-candidates.md),
  [ADR-0011](0011-target-scoped-parser-context.md),
  [ADR-0095](0095-audiobook-names-in-the-parser.md)
- Issue: [#131](https://github.com/solarr-app/solarr/issues/131)

## Context

ADR-0095 gave audiobooks a parser of their own. Films and episodes still shared
`parse()` and `ParsedRelease`, so a caller that knew its kind had to know which fields
apply, and the package offered `parse()` beside `audiobook_parser` without saying that
the former is for video.

Of 1,905 TV readings in the golden file, none states an edition, a film id or
hardcoded subtitles. A film reading never has `episodes`. The two kinds can be
separate types without losing a fact.

## Decision

### 1. The root exports `tv_parser` and `movie_parser`

```python
from solarr_parser import audiobook_parser, movie_parser, tv_parser
```

Both offer `parse`, `parse_candidates`, `parse_path` and `parse_path_candidates`, and
return `TvRelease` and `MovieRelease`. `tv_parser` adds `parse_season_title`. They pick
from the readings the shared functions find and read nothing themselves. Which one they
pick is decided in sections 2 and 3.

The shared functions and `ParsedRelease` stay as they are, for released callers and
for one that weighs both kinds.

### 2. `tv_parser.parse()` returns nothing for a name that reads best as a film's

Film names often hold numbers that also read as an episode: `1776.1979.720p` as S17E76,
`Name (2016) {tmdb-43074}` as season 4. A caller expecting TV would be handed a wrong
episode with no sign of doubt. In the golden file 20 names read best as a film and also
have a TV reading, and all 20 of those readings are wrong. They remain in
`tv_parser.parse_candidates()`.

"Best" is judged without the caller's context. A context favors a reading that states
its title, and in `Dark.2017.S01E01` only the film reading is titled "Dark"; the episode
is of "Dark 2017". Judged with a context of each name's own title, 118 of 1,649 episodes
were lost. The context still chooses between TV readings.

`movie_parser.parse()` does not mirror this. It returns the best film reading even where
an episode ranks first, since a film's name is the one that misleads. The gain is small:
32 names from Radarr's tests have their film reading behind an episode's, and about 8 of
them are clearly films (`Movie Title (2018) Telugu DVDScr X264 AAC 700 MB`). The price is
that an episode's name often gives a film too, so the kind has to come from the caller.
For a path, a film the file's name states comes before one its folder states.

### 3. A name that states neither numbering nor a year

Neither parser guesses. `movie_parser` reads some of these under a context that states
the title. `tv_parser.parse_season_title()` reads a season named only by its title. It is
separate because almost any name reads that way, and returns nothing for a name that
already reads as an episode or a film.

### 4. Anime is TV

Absolute numbering is a way to number episodes, not a kind of media. One show is
released as both `Title - 13` and `Title S02E01`, 109 names in the golden file have both
readings, other series use absolute numbers too, and an anime film is a film. A series'
numbering stays a hint, `TitleContext.preferred_shape`.

### 5. Matching keeps reading both kinds

`MovieModule` and `TvModule` each claim only readings of their kind, but both go on
seeing all of them, through the shared reader of ADR-0090. The other kind's reading is
evidence. Given only its own, `TvModule` claimed `1776.1979.EXTENDED.720p` as S17E76 of a
series called "1776": the film reading that names the title was gone.

Comparing both ways over the golden names, no claim was lost and claims were added for
107 names. Most of the added ones are right, and were held back only because the
comparison's library also had a series titled like the weak film reading. A few are
wrong like `1776`. A wrong claim can replace a good file, so matching stays as it is.

`TvModule` uses `tv_parser` where a folder's name alone is asked for its season.

## Alternatives considered

1. **`tv_parser.parse()` returns the first TV reading, as for films.** One rule for both
   kinds is easier to state, but it returns the 20 wrong episodes in Decision 2.
2. **`tv_parser.parse()` and `movie_parser.parse()` both return only a name's best
   reading.** Rejected: the film parser would then miss the films above.
3. **A parser for anime.** Rejected in Decision 4: it would miss valid readings or
   repeat the TV grammar.
4. **Remove or deprecate `parse()`.** Not now: it is released, and matching needs both
   kinds.

## Consequences

- A caller that knows its kind gets a type with only that kind's facts.
- Neither parser tells the kinds apart: many episode names also read as a film.
- The package has two ways to read a video name. The docs point to the parsers of one
  kind first.
