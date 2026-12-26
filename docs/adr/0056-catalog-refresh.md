# ADR-0056: Catalog refresh and monitoring of newly listed items

Status: accepted (2026-10-11), amended 2026-10-11 (Decision 9),
2026-12-26 (Decision 10) and 2026-12-23 (Decision 6: a movie is due after 150 days, not Radarr's 180, by
[ADR-0083](0083-default-metadata-sources.md)).
Problem: the episode catalog is frozen at add time.
Builds on: ADR-0055 (scheduled host tasks), ADR-0026 (host-owned target facts),
ADR-0025 (compat ids).

## Problem

A target's catalog, air dates and metadata are written once, at add. A running
series never gains the episodes or seasons its provider announces later, so
Wanted, the calendar and the search sweep (ADR-0055) cannot cover them, and a
season premiere is missed entirely. Upstream refreshes on a schedule and on
demand. Once the catalog grows, a new item needs the monitoring upstream would
give it: today an unflagged item reads as monitored, so a series added with
`monitorNewItems: none` would have every later episode grabbed.

## Upstream behavior (verified 2026-10-11)

Sonarr `develop` @ `cab419a`, Radarr `develop` @ `2c205ed`:

- `TaskManager`: `RefreshSeriesCommand` every 12 h, `RefreshMovieCommand`
  every 24 h; neither is configurable. A manual command refreshes the named
  titles, or all of them.
- Scheduled runs skip titles: Sonarr `ShouldRefreshSeries` refreshes when the
  last sync is over 30 days old, an aired episode is still titled "TBA",
  or (synced over 6 h ago) the series is not ended or its last episode aired
  in the last 30 days. Radarr `ShouldRefreshMovie` and TMDB's change list do
  the same for movies (180 days / 12 h / not yet released / recent physical
  release).
- `RefreshSeriesService.UpdateSeasons`: a new season 0 is unmonitored; any
  other new season is monitored when `MonitorNewItems == All`. An existing
  season keeps its flag.
- `RefreshEpisodeService.GetMonitoredStatus`: a new episode 0 of any season
  but 1 is unmonitored; otherwise it takes its season's flag. Existing
  episodes keep their flag and take the provider's numbering, title and air
  date. Episodes match on season and number. Unlisted episodes are deleted.
- `RefreshSeriesCommand { SeriesIds, SeriesId (legacy), IsNewSeries }`,
  `RefreshMovieCommand { MovieIds, IsNewMovie }`; an empty list means all.
  `SeriesResource.monitorNewItems` is stored on PUT.

## Decision

1. **Per-kind refresh, core-blind pass.** `LibraryWriteService` gains
   `refresh_series` and `refresh_movie`, registered per owner at the
   composition root like the add bindings. Core
   (`solarr.catalog_refresh.CatalogRefreshService`) knows only targets, their
   owner and the metadata providers. Each refresh reads the title again by the
   identifiers its record and stored metadata carry, preferring the provider
   instance that supplied it, and writes the new aggregate, the new items'
   flags and the new metadata in one transaction. Target and item keys never
   change: files, history, flags and compat ids hang on them.
2. **Series merge.** A listed episode matches a held one by provider identity
   across the whole listing first, then, among the episodes still unmatched,
   by season and number (an imported series keys episodes `s01e01`). Matching
   identity first keeps a renumbered episode's file with it whatever order the
   provider lists episodes in. Matched episodes take the provider's numbering,
   air date and absolute number; an absolute number the provider repeats
   within a season is kept on the first episode only, as the importer does.
   **Departure:** an episode the provider no longer lists is kept, with its
   file, flag and history; it is dropped from the
   catalog only when the provider's numbering now names another episode at its
   season and number. A held episode the provider lists at a locator an
   earlier listing already took keeps its old place the same way. Its file and
   flag rows then remain without a catalog
   entry, as on any aggregate replace; the library's orphan handling owns
   them. Title and external ids follow the provider; aliases are the
   provider's, then the old title, then the held aliases, deduplicated by
   normalized title so a retitle that only changes punctuation adds nothing.
   The provider is asked outside the write lock; the record, flags and
   `monitorNewItems` are read again and merged under it, so an edit committed
   meanwhile is not undone. An unchanged title is not rewritten and publishes
   nothing; its metadata's refresh time still moves.
3. **New items' flags follow Sonarr.** Episode 0 of a season other than 1:
   off. Otherwise its season's flag: for a season already held, "any of its
   episodes is monitored" (Solarr stores no season flag; this is how the compat
   season read answers); for a new season, off for season 0 and the series'
   `monitorNewItems` otherwise. Every new item gets an explicit flag, because
   native reads take a missing flag as monitored and compat reads as not.
   **Gap:** upstream keeps a season's stored flag, so a monitored season whose
   episodes were all unmonitored one by one still monitors its new episodes
   there and not here.
4. **`monitorNewItems`** is stored on `target_details.monitor_new_items`
   (migration `0029_monitor_new_items`, default `all`), outside
   `TargetDetails`, so writers that replace a target's details keep it. Compat
   series add and PUT store it; compat series reads return `all`/`none`
   instead of `""`. The Sonarr importer reads v4's `Series.MonitorNewItems`
   (0 All, 1 None); a v3 database has none and keeps `all`. Radarr has no
   such field.
5. **Movies.** Title, year, aliases and ids follow the provider; editions and
   keys stay. The refreshed metadata updates release dates and artwork.
6. **Schedule.** Task `catalog.refresh` on the ADR-0055 scheduler, registered
   after the search sweep. It runs hourly and stops starting titles once a
   pass has run 10 minutes, least recently refreshed first, so the first pass
   over a large imported library spreads over several hours instead of
   holding the scheduler. A title refreshed in the last 11 hours is not due,
   which keeps each title near Sonarr's 12-hour cadence. Otherwise:
   - a target whose module dates its items follows Sonarr's
     `ShouldRefreshSeries`: due when never refreshed or over 30 days old, or
     while an item is dated in the last 30 days or later, or an item is
     undated beside dated items of its group (Sonarr's aired "TBA" episode);
   - a target that dates no item (a movie) follows Radarr's
     `ShouldRefreshMovie` over its stored release dates: due when never
     refreshed or over 150 days old, or while no release date is known or one
     is upcoming or in the last 30 days.
   Both rules read item dates and stored metadata only, so core stays
   media-blind. One target's failure is logged at WARNING and does not stop
   the pass; the pass logs one INFO line. A provider instance that fails is
   passed over for the next capable one. A title whose scheduled refresh
   failed waits out the fresh window before the next try (held in memory), so
   titles whose provider keeps timing out cannot spend every pass's budget.
7. **Manual and compat.** `POST /api/v1/library/{owner}/{key}/refresh`
   (`library.manage`) refreshes one title in the request: one title is one
   provider lookup. It answers 404 for an unknown target, 422 when the title
   carries no identifier to look it up by, and 502 when no provider answered.
   There is no native refresh-all route; the schedule covers it. Compat
   `RefreshSeries` (`seriesIds`, or legacy `seriesId`) and `RefreshMovie`
   (`movieIds`) run as a command job on the generic lane, with no skip; no ids
   means every title of that kind, and an unknown id is refused with 400. The
   job fails when no title could be refreshed. A refresh that changed a title
   publishes `TargetRefreshed`, which the change feed announces.
8. **Import.** A Sonarr re-import keeps held episodes the source no longer
   has, except one whose season and number the source now holds under its own
   key (an episode a refresh keyed by provider id): that is the same episode,
   and the source's key replaces it. A kept episode drops an absolute number
   the source now gives another episode.

9. **One numbering per catalog.** Matching by season and number is
   sound only when the listing numbers episodes as the catalog does. Upstream
   never meets the question: Sonarr's catalog always comes from TVDB through
   its Skyhook proxy, and `RefreshEpisodeService.RefreshEpisodeInfo` matches
   existing episodes by season and number alone. Solarr asks whichever
   provider answers, and TVmaze numbers anime and long-running series
   differently from TVDB: the first production pass added 1,568 duplicate
   episodes under TVmaze keys to five imported series (One Piece 1,181), most
   of them monitored because their TVmaze seasons were new. So:
   - a series' catalog numbering (`media/tv_catalog.catalog_numbering`,
     beside `TvModule`) is TVDB when any episode carries an imported
     `s01e02` key (upstream's numbering, whatever a refresh added beside
     it), otherwise the one identifier namespace its provider-derived keys
     encode. A catalog whose provider keys disagree with no imported key to
     settle it is refused until repaired;
   - a listing in the catalog's own numbering is always accepted. A catalog
     built from a provider refuses a listing in another numbering. An
     imported catalog accepts a foreign listing only when its numbering
     demonstrably agrees (`listing_refusal`), setting specials aside (each
     provider numbers them its own way):
     - it places at least 90% of the held episodes at their season and number;
     - it lists every season but the last held one exactly as held, the same
       episode numbers and no others: a season one short or one long (a
       two-parter listed once or twice) shifts every later number, and its
       dates and titles would land on the wrong episodes;
     - when it adds episodes, it places every held episode of the last held
       season (a last season split in two leaves held episodes out), and each
       addition lies after that season's last number or in a later season and
       is not dated before the latest date it gives a held episode;
     - of the held episodes both sides date, 90% agree within a day.
     Imported catalogs carried no air dates at first, so for them the
     date conditions often have nothing to compare; the placement conditions
     carry the check. TVmaze's One Piece season 1 places only TVDB season 1's
     episodes; Demon Slayer's TVmaze season 2 lists one more episode than the
     held season 2. A normal airing series that TVmaze numbers as TVDB does
     (production has no TVDB instance) keeps gaining its new episodes. A
     listing that adds an episode inside an earlier season (an unaired pilot
     appended to season 2) is refused as a whole: by counts alone it cannot
     be told from a split two-parter;
   - the refresher passes core a check (`ResultCheck`, generic: any media
     type's refresher may refuse a listing) and a native test. The check is
     repeated under the write lock and refuses the same way. Core's fetch
     passes over a refused provider for the next capable one, asking a
     refused instance once per refresh, and keeps an accepted foreign answer
     only as a fallback while a provider in the catalog's own numbering may
     still answer: TVDB is preferred when enabled. When every answer is
     refused the refresh changes nothing and fails with
     `RefreshRefusedError`; a pass logs each at DEBUG and the refused titles
     in one WARNING, backing them off like any failure;
   - a foreign listing's specials are neither merged nor stored, and a held
     special it does not list is not counted as dropped;
   - the merge never clears what a listing does not supply: a matched episode
     keeps its held absolute numbers when the listing gives none (TVmaze
     never does), and its held air date when the listing gives none.
     Production lost 3,514 imported absolute numbers this way before the fix;
   - new-item monitoring is unchanged and is upstream's: an episode of a held
     season takes that season's flag, a new season follows
     `monitorNewItems` (`UpdateSeasons`, `GetMonitoredStatus`). The duplicates
     were monitored only because the foreign numbering made their seasons new;
   - `solarr --database PATH catalog repair-duplicates [--dry-run|--apply]
     [--restore-from OLDER_DB]` (host stopped; dry run by default, though
     opening the database runs pending migrations; one transaction;
     idempotent) removes what `refresh_duplicates` finds. It judges the
     series' stored listing (the one the last refresh merged) against the
     episodes in the catalog's own numbering by the rule above: a
     foreign-keyed episode stays only when that listing is accepted and adds
     it (same identifier, season and number); every other one (a special, one
     of a refused listing, one no stored listing accounts for) is a
     duplicate. Positions and dates alone cannot decide: an imported catalog
     has no dates, and TVmaze runs One Piece to far more seasons than TVDB, so
     its duplicates sit "after" the held run. Removing a genuinely new episode
     is undone by the next agreeing refresh. Each series reports the basis it
     was judged on. One that an item file, a grabbed or imported acquisition
     (one that got a release or a transfer), a search reservation, an
     unfinished search operation or a blocklist entry names is kept,
     unmonitored and reported. A failed acquisition that never got a release
     or a transfer, and a finished search operation, are leftovers of the
     sweep searching the duplicate: they go with it (acquisition items,
     history, the search's job and with it the operation), unless they also
     name an item that stays, which keeps them and all they name. Flags and
     sweep backoff rows of removed items go too. A mixed catalog with no
     imported key is reported and left alone;
   - `--restore-from` reads an older Solarr database read-only and puts back
     absolute numbers an episode matched by (owner, target, item key) lost,
     where the live episode holds none and no other episode of its season
     holds the number; a different live value, or a number another episode
     holds, is reported as a conflict and left. The source is opened read-only and
     never migrated, so it must be at a schema this version reads; one it
     cannot read is refused before anything is written. Air dates are compared and
     counted, never changed: the upstream importer stored none at first,
     so an older database rarely has any, and live dates come from a provider
     whose numbering was checked above.

10. **English titles and descriptions from TVDB** (amended 2026-12-26,
    [#42](https://github.com/solarr-app/solarr/issues/42)). TVDB names
    and describes a series and its episodes in the series' original language, so
    for a series made in another language a lookup also requests the English series
    translation and the paged English episode list, matched by episode id. A title
    or description without an English version stays in the original language, and
    the original series title becomes an alias (ADR-0054). A translation request that fails, or answers without
    data, fails the whole lookup, where falling back to the original titles would
    let a brief outage replace stored English ones. A refresh then passes over the
    source as for any failure: the stored titles stay, unless another source's
    listing is accepted for an imported series (Decision 9), whose titles it then
    takes. The cost is that such a series cannot be added from TVDB during that
    outage either. An old title a person removed in the alias editor is not added
    back as an alias when the title changes.

## Alternatives

- **Upstream deletion of unlisted episodes.** Loses a file's catalog entry
  and history when a provider merges or drops an episode.
- **A stored season flag.** Matches upstream exactly but adds a TV-only model
  and a second source of truth beside episode flags; the any-episode rule is
  what compat already reports.
- **Matching a foreign listing by air date and title**. Imported
  episodes carry no air date or title, and anime titles and dates repeat
  across numbering schemes; a wrong match would move a file to another
  episode. The agreement check uses dates only to refuse.
- **Refreshing imported series from TVDB only** (first fix). Safe,
  but production has no TVDB provider, so no imported series would gain a new
  episode; the agreement check keeps the common case working and refuses
  exactly the divergent series.
- **Mapping numberings per series** (scene/XEM style). Fixes the divergent
  series too, but needs a mapping source Solarr does not have; tracked with
  anime season mapping.
- **Refresh everything every pass.** Simple, but upstream's skip rule exists
  to keep metadata API use proportional to change.

## Consequences

- Ongoing series gain new episodes within about 12 h of the provider listing
  them, and the sweep (ADR-0055) and a later RSS pass can then
  cover them.
- Each pass reads every title's stored refresh time in one query, and a
  movie's stored release dates when its rule needs them; only due titles cost
  a provider lookup.
- A provider that renumbers can move an item's season and number; the file
  stays attached to the item.
- Native add has no `monitorNewItems` input yet; such targets default to `all`.
