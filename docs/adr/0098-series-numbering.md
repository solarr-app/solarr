# ADR-0098: how a series is numbered is a choice with a proposal

- Status: accepted; implemented
- Date: 2026-12-30
- Scope: `preferred_shape` of a TV record: who sets it, what an add proposes,
  and what happens to series already held
- Issue: [#140](https://github.com/solarr-app/solarr/issues/140)
- Builds on: [ADR-0011](0011-target-scoped-parser-context.md),
  [ADR-0050](0050-media-owned-configurable-naming.md),
  [ADR-0060](0060-movie-minimum-availability.md)

## Context

A series' preferred shape decides which indexer categories a search asks, how
packs and bare numbers are read, which naming format its files get and what the
Sonarr surface answers as `seriesType`. Only an import from Sonarr set it, so one
show behaved differently depending on how it arrived.

Sonarr's add form asks for a series type, remembers the last one and never detects
anime. Seerr detects it by a TMDB keyword and sends the type with its add.

## Decision

- **A module states the numbering.** `NumberedModule` answers a target's current
  numbering, the choices and what its metadata suggests, as
  `AvailabilityGatedModule` does for a movie's stages. Core passes the words
  through. TV has `standard`, `daily` and `anime`; movies and audiobooks have none.
- **Storage is unchanged.** `anime` is the shape `absolute-episode`, `daily` is
  `dated-episode`, `standard` is none, as the Sonarr import stores them. Any
  other stored shape reads as standard, and stating what holds does not rewrite it.
- **An add takes the stated numbering, else the proposal**: anime for the genre
  "Anime", or "Animation" in Japanese (`media/tv_anime.py`), otherwise standard.
  The rule applies where the series is written, so a request, whose person sees no
  such choice, gets it too. Daily is never proposed: metadata does not say it.
- **A held series never changes by itself**, not on a refresh either, because its
  new files would be named by another format than those it has. Its page says what
  its metadata suggests, `GET /api/v1/library?numbering_suggested=true` lists every
  such series, and the bulk edit changes several at once.
- **A write that states no numbering keeps it**: `PUT /api/v1/series/{key}` and
  `solarr series update` without a shape used to clear it. An explicit null is standard.
- **The Sonarr surface follows upstream**: `seriesType` is stored on add and
  `PUT`, absent is `standard`, and nothing is detected there.

## Alternatives considered

- **Numbering held series on upgrade.** Changes how their files are named without
  being asked.
- **Remembering the last choice in the add form, as Sonarr does.** The numbering
  is a fact about one title. Remembered, it would replace the proposal for the next.
- **A stored "undecided" state**, so that a rejected suggestion stays rejected. It
  needs a migration for a few wrongly suggested titles, which stay in the review
  list and change nothing there.
- **A column in the Library summaries for the review filter.** Also a migration.
  The filter is used rarely, so it reads the library as the cutoff filter does.

## Consequences

- Existing files keep their names until they are organized.
- An anime series without absolute numbers in its metadata is searched as anime
  and named by the standard format, as before.
- A re-import from Sonarr still states the numbering Sonarr holds.
