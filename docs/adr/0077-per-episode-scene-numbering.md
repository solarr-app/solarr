# ADR-0077: Per-episode scene numbering

Status: accepted (2026-11-28).
Scope: per-episode scene numbering (matching, searches, storage, API, CLI, compat and
the web editor).
Builds on: ADR-0075 (season-title packs), ADR-0061 (season searches and packs),
ADR-0015 (target-local media claims).

## Problem

Release groups often number an anime differently from TVDB: one long TVDB
season is two scene seasons, or a scene release covers two TVDB episodes.
Upstream keeps `SceneSeasonNumber`, `SceneEpisodeNumber` and
`SceneAbsoluteEpisodeNumber` on each episode, fills them from TheXEM, and
matches a release by them before TVDB's numbers. Solarr had no scene
numbering. A release named `Show.S02E01` for TVDB's `S01E14` matched nothing,
or matched the wrong episode, and the compat API answered
`useSceneNumbering: false` always.

## Decision

1. **A person enters the numbers per episode.** `TvRecord.scene_numbers` holds
   one `SceneNumber(episode, season, number, absolute)` for each episode whose
   release names do not follow TVDB. `season` and `number` come together, and
   the pair, `absolute` or both is given. Several episodes may share a scene
   number. The TV module validates the list as it validates any series write.
   TheXEM as a source is a separate slice (S4), planned since 2026-12-02.
2. **Upstream's lookup order, for every scene source.** In `ParsingService`
   order:
   - Standard numbers: an entered scene `(season, number)` first, then TVDB's
     (`GetStandardEpisodes`).
   - A full-season pack: the episodes numbered into that scene season first,
     then TVDB's season (`GetEpisodesBySceneSeason`). A season-title pack
     keeps the alias season, which is a TVDB season (ADR-0075).
   - An anime number: in a season from a season-scoped alias, or a parsed
     season above 1, the scene episode of that season first, then TVDB's.
     Otherwise an entered scene absolute number first, unless several
     episodes share it. The TVDB absolute number is last (`GetAnimeEpisodes`).

   Two rules cover what a person's list leaves out, where upstream has
   TheXEM's complete one:
   - **An unentered episode.** TheXEM maps every episode of a series it
     remaps, so upstream's scene season lookup finds them all. A person
     enters only the episodes that differ. So an episode with no entered pair
     keeps its TVDB pair as its scene number, unless an entered episode holds
     that pair, and is in its TVDB season's scene season. With TVDB
     S01E14-E26 entered as scene season 2, an `S01` pack is E01-E13, not all
     26, and TVDB S02E01-E12 stay out of scene season 2. With TVDB S00E01
     entered as scene S01E13, an `S01` pack is E01-E12 and the special, not
     the special alone.
   - **A season-scoped title.** Its season is a TVDB season, unlike
     upstream's scene mapping season. A scene number that lands outside that
     season is a miss, and the TVDB number of the season is read.
     `Title Kanketsu-hen - 01`, scoped to TVDB season 2, stays S02E01 even
     when scene S02E01 is TVDB S01E14.

   With nothing entered the indexes are empty and matching is unchanged.
   Upstream reads files already in the series folder with TVDB numbering
   (`sceneSource = false`). Every Solarr caller resolves a release or an
   incoming file, so all of them read scene numbers first. A manual import of
   a file already named by TVDB numbers, for a series with scene numbering
   entered, can therefore be read by its scene meaning. Revisit if a library
   rescan starts resolving names.
3. **Stored on the episode, kept by any write that does not state them.**
   The numbers are three nullable `tv_episodes` columns (migration 0049), as
   upstream keeps them on `Episode`. `scene_numbers = None` on a replacement
   keeps the held entries of the episodes it still has, so a metadata refresh
   or a series edit never drops them. A refresh or a catalog repair that
   rebuilds the held record with fewer episodes drops only the entries of
   those it removes (`with_episodes`). Only the editor's list replaces them:
   `PUT /api/v1/series/{key}/scene-numbers`, `solarr series
   set-scene-numbers`, or the title page's Scene numbering editor. The
   editor sits beside the alternative titles and picks each row's episode
   from the series' own list. Amended 2026-12-02: the title page shows it only
   for a series with numbers entered. Few series need them, and a person has no
   way to know the right ones from the page: a release named `S02E01` does not
   say whether its group means TVDB's S02E01. The first entry is made through
   the route or the CLI until TheXEM fills them in (S4).
4. **Searches ask by them.** An episode with a scene pair is searched by it,
   and a season search by the scene season its episodes are numbered into,
   as upstream asks for `SceneSeasonNumber ?? SeasonNumber` and
   `SceneEpisodeNumber ?? EpisodeNumber` (`ReleaseSearchService`). Episodes
   sharing a scene number are one query. A season-scoped alias still filters
   by TVDB season (ADR-0075).
5. **Compat answers them as upstream does.** An episode carries
   `sceneAbsoluteEpisodeNumber`, `sceneEpisodeNumber` and `sceneSeasonNumber`
   in upstream's key order, each omitted when null. `useSceneNumbering` is
   `true` once any episode has scene numbering entered.

## Consequences

- Series-level scene mappings that state a scene season for a title were a
  separate gap here: an alias held no scene season. Amended 2026-12-19:
  `TitleAlias.scene_season` holds it, beside the TVDB season it
  stands for. A search under that title asks for the scene season, and a
  release under it is read back into the TVDB season; the episode number is
  the scene number when the episode is scene-numbered into the alias' season,
  else TVDB's. Amended again the same day: a title may hold one
  entry per season, told apart by release season. The reading rule and its limits are D-17 in
  [divergences](../divergences.md).
- A manual import of TVDB-named files is read by scene numbers first, as
  Decision 2 notes.
- `unverifiedSceneNumbering` stays `false` for manually entered numbers;
  extrapolated TheXEM entries set it `true` per [ADR-0080](0080-thexem-scene-numbering.md).

## Alternatives considered

- **A separate table keyed by episode.** It would survive a replacement
  without the carry-over, but it is a second join on every TV read. The episode
  already owns its other locators, so the numbers are columns there.
- **Upstream's `UseSceneNumbering` as a separate switch.** It would add a
  state with no effect: upstream sets it exactly when TheXEM has mappings, and
  here that is exactly when entries exist.
