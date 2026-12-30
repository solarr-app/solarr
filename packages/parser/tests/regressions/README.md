# Solarr regression fixtures

Language-neutral cases from Solarr's own bug reports. They live outside
`../corpus/sonarr/` and `../corpus/radarr/`, which are byte-faithful extractions of
the upstream fixtures and never gain Solarr cases.

Every file has the same top level:

| Key | Meaning |
| --- | --- |
| `source` | Where the cases come from: `project`, `issue`, `upstream_reference`. |
| `assertion` | Which of the six contracts below every case in the file states. |
| `cases` | The cases. Each has `postTitle`, the release name to parse. |

A case with `contextTitle` is parsed with a title context naming that one
library target; without it the parse is neutral. A key that a case leaves out
states nothing.

## `assertion: primary`

The primary interpretation of `postTitle`.

| Key | Expected |
| --- | --- |
| `title` | The parsed title. |
| `seasonNumber` | The only season number. |
| `seasonNumbers` | All season numbers, in order. |
| `episodeNumbers` | Episode numbers within the season. |
| `absoluteEpisodeNumbers` | Absolute episode numbers. |
| `specialAbsoluteEpisodeNumbers` | Decimal special numbers. |
| `isSpecial` | Whether the reading is a special. |
| `allTitles` | The titles the name states, in order; empty when it states one. |

## `assertion: movie`

The primary interpretation of `postTitle`, which is a movie reading.

| Key | Expected |
| --- | --- |
| `title` | The parsed title. |
| `year` | The year, or null. |
| `edition` | The edition, or null. |
| `normalizedTitle` | The matching key. |

## `assertion: reading`

One interpretation among all candidates. The candidates include a reading with
exactly this `title`, `seasonNumbers` and `absoluteEpisodeNumbers`.

| Key | Expected |
| --- | --- |
| `absent` | Titles no candidate may carry. |
| `noSeasonPack` | When true, no candidate is a full-season pack, spans several seasons or states per-season episode numbers. |

## `assertion: candidate-titles`

The whole candidate set under `contextTitle`.

| Key | Expected |
| --- | --- |
| `titles` | Exactly the set of titles the candidates carry. |

Every neutral candidate is also still present: a context never removes one.

## `assertion: subtitles`

The primary interpretation of `postTitle`.

| Key | Expected |
| --- | --- |
| `subtitleLanguages` | Exactly the subtitle languages, in order; `unknown` is subtitles named without a language. |
| `languages` | Optional: exactly the audio languages, in order. |

`../test_regressions.py` runs every file here, so a new fixture needs no new
test code.

## `assertion: kinds`

What `tv_parser` and `movie_parser` return for `postTitle`.

| Key | Expected |
| --- | --- |
| `tv` | The TV release: `title`, `seasonNumbers`, `episodeNumbers` and `absoluteEpisodeNumbers`. Null when the TV parser returns none. |
| `tvCandidates` | How many TV readings there are, weak ones included. |
| `movie` | The film release: `title`, `year`, `edition` and `tmdbId`. Null when the film parser returns none. |
