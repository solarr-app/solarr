# ADR-0061: Season searches and season packs

Status: accepted (2026-10-11). Decision 4 amended by
[ADR-0085](0085-partial-season-packs.md): a setting may let a pack through that
does not improve every present file.
Amends: ADR-0021 (a grab acquires exactly its request; a transfer imports as
one file), ADR-0022 Decision 5 (the bar is every covered file), ADR-0040
Decision 8 and ADR-0046 (import refusals per file of a pack), ADR-0054 (query
shape), ADR-0018 (the `IndexerQuery` contract, additively).

## Problem

Season packs were rarely found or grabbed. `TvModule.search_queries` always
searched `Title S01E01` for the first requested episode, so packs named
`Title.S01…` rarely came back. `IndexerQuery` carried only text and categories,
so a Torznab/Newznab indexer never received a structured `t=tvsearch`. An
acquisition accepted a release only when its preferred claim equalled the
request exactly, so a pack was tried only when every episode of the season was
wanted, which Sonarr's compat missing search alone requested.

## Upstream behavior (verified 2026-10-11)

Sonarr `develop` @ `cab419a`:

- `ReleaseSearchService.SeasonSearch` groups the requested episodes by scene
  season. Season 0 goes to `SearchSpecial` (one search per episode), a group of
  one is a `SingleEpisodeSearchCriteria`, and a group of several is a
  `SeasonSearchCriteria`. `EpisodeSearchService.SearchForBulkEpisodes` (missing
  and cutoff searches) groups by series and season the same way.
- `NewznabRequestGenerator`: a season search needs `season` in the caps'
  `tv-search` `supportedParams`, and an episode search needs `season` and `ep`.
  Tier 1 sends the series identifiers with `t=tvsearch&season=N` (plus
  `&ep=M`). All supported ids are sent together when the caps state
  `supportedParams` (`SupportsAggregateIdSearch`) and one besides IMDb is
  usable. Otherwise the first of tvdb, imdb, rid, tvmaze and tmdb is sent.
  Tier 2 searches by title (`title=` when supported, else `q=` with
  `GetCleanSceneTitle` unless the engine is `raw`), and `HttpIndexerBase`
  runs it only when tier 1 returned nothing. Season 0 is sent as `00`.
- `NewznabCapabilitiesProvider` caches caps for seven days. Caps without
  `searching` mean the defaults `q,rid,season,ep` without aggregation, and a
  `tv-search` that is absent or not `available="yes"` means no TV search. A
  failed request or a non-caps document fails the search.
- `EpisodeRequestedSpecification` accepts a release that covers any requested
  episode. `SeasonMatchSpecification` requires a season search's release to
  state the searched season. `SingleEpisodeSearchMatchSpecification` refuses a
  full season in a single-episode search. `MultiSeasonSpecification` refuses
  multi-season releases.
- `UpgradeDiskSpecification` checks the file of every episode the release
  covers. Under `MonitoredEpisodesOnly`, which season searches set,
  `MonitoredEpisodeSpecification` refuses a release with any unmonitored
  episode.
- `FullSeasonSpecification` refuses a full-season release with an episode that
  has no air date or airs more than 24 hours from now. `develop` has no
  release-profile override for it: `AllowSeasonPackWithoutAllEpisodesAired`
  does not exist at this commit.
- `DownloadDecisionComparer` orders by quality (with revision), custom-format
  score and protocol, then `CompareEpisodeCount`. That puts a full season
  first, then fewer episodes, or more for an anime series, ahead of peers and
  size.

## Decision

1. **Plugin contract.** `IndexerQuery` gains `title`, `season`, `episode` and
   `identifiers` (`MetadataIdentifier` values: `tvdb`, `tmdb`, `imdb`, …),
   all optional. `query` remains the whole request as free text, so an
   adapter that ignores the new fields behaves as before. An `episode` needs a
   `season`, and neither may be negative. The change is additive, so the
   contract version stays 1, as with `FeedRequest`.
2. **TV queries.** `search_queries` returns `IndexerQuery` values. Several
   episodes of one numbered season are one season query (`Title S01`, season,
   no episode). A single episode, and each special, is an episode query.
   Each query runs under every title that ADR-0054 selects, titles in the
   outer loop: every scope's canonical-title query goes first, and
   alternate-title queries stop once the search holds 16 queries per indexer
   (or one per scope, when there are more scopes). The series identifiers
   ride on the canonical title's queries only, so aliases search by title and
   the id request is not repeated per alias. Movies keep their single text
   query.
3. **Built-in adapter.** A query with a season follows upstream's two tiers
   and parameter choices. Solarr departs from upstream when `tv-search`
   cannot serve the query, through no TV search, a missing `season`/`ep`, or
   neither a usable id nor a title parameter. In those cases the adapter sends
   the free-text `t=search&q=<query>` it sent before, where upstream sends
   nothing, so an indexer without TV search keeps working.
   - **Caps are kept for seven days, across processes.** A bounded search runs
     a pickled copy of the adapter in a fresh process, so the adapter itself
     cannot remember the caps. The plugin API gains an optional
     `CapabilityCachingIndexer` protocol (additive; the contract version stays
     1). Once per `CAPABILITIES_TTL` (seven days, upstream's cache) per
     running instance, the host reads the caps under a deadline of at most
     half the search budget. It hands the answer to the long-lived adapter,
     which carries it into every bounded call. A reconfigured instance is a
     new adapter and is read afresh. A search never waits on another
     search's read. While a read is in flight, a search runs with the caps the
     adapter already holds. If the adapter holds none, the search runs on a
     copy told it has none, which searches by text.
   - **Unreadable caps degrade, not fail.** Upstream fails the search when
     the caps cannot be fetched. Solarr does not, because a caps failure would
     otherwise fail searches that worked before this decision and feed the indexer
     back-off (ADR-0059). Any failure (transport, non-XML, not a caps document,
     or a Newznab `<error code description>`, whose description is
     reported) is logged as a warning and the search runs as free text. The
     host asks again after `CAPABILITIES_RETRY` (one hour).
4. **Partial-scope acceptance (exact scope relaxed).** Core accepts a release
   whose preferred claim (ADR-0023) covers any requested item, instead of
   exactly the request. Every present file among the covered items is a bar
   the release must clear (ADR-0022 Decision 5, with ADR-0058's rules), and the
   size gate judges the runtime of every covered item. A grab, automatic or
   manual, acquires the covered items, and the acquisition's `item_keys` are
   those items. Import, its upgrade refusals, the queue and later searches
   therefore see every episode the pack brings.
5. **Media-owned rules** (`ClaimScopedModule`, optional; core names no media
   type). The TV module states:
   - a mismatch, never grabbable: a pack of season 0, since specials are
     never a pack (a claim spanning several seasons was one too, until the
     amendment below);
   - a refusal a person may overrule: a pack of several seasons, a
     pack for one requested episode it covers more than, and a pack with an
     episode not yet aired;
   - a preference: a full season first, then fewer episodes, or more for an
     absolute-numbered series. It ranks after the quality grade (quality,
     format score, revision) and before seeders and size.
6. **Covered items beyond the request.** Core refuses (overrulably) a release
   that also covers an item recorded unmonitored, or an item in another live
   acquisition. The requested items are a person's or the host's choice, so
   only the others are checked for monitoring.
   - **Requested items already downloading.** A requested item in a live
     acquisition takes a release only as an upgrade over the queued release,
     as upstream's `QueueSpecification` requires. The queued release is
     graded as the item's file by the same profile. The refusal reads
     "already downloading …" and a person may overrule it. The queued
     release itself (same download link) is exempt, because the client
     reuses that transfer. The check on covered items beyond the request reads
     the same live-acquisition view, with the same exemption.
   - **No second search in the same pass.** The missing-search sweep and the upgrade
     run keep the items each of their grabs covered, as RSS sync does, and do
     not search them again in the same pass. A multi-episode release grabbed
     for one episode is then not downloaded again for the next.
7. **Unaired, by date.** Solarr stores air dates without a time. A pack's
   episode is unaired when it is dated today or later (UTC), or undated in a
   series that dates its episodes. This is the Wanted lists' own rule
   (`media.presentation.unreleased`, ADR-0058), shared rather than restated.
   Upstream's 24-hour allowance and its refusal of every undated episode
   cannot be stated more exactly from a date.
8. **Compat bulk search.** `SearchForBulkEpisodes` (missing and series
   searches) starts a season scope for any group of several wanted episodes in
   a numbered season. One acquisition grabs one release, where upstream grabs
   every non-overlapping accepted release, so the episodes that the grab did
   not cover are then searched one by one. A scope that raised gets no
   fallback (it may have dispatched).
9. **Packs import per file.** This amends the completed-download
   import (ADR-0021, ADR-0040 Decision 8, ADR-0046). Upstream
   (`ImportDecisionMaker`, `ImportApprovedEpisodes`,
   `MatchesGrabSpecification`, `NotSampleSpecification`,
   `UpgradeSpecification`, `CompletedDownloadService`, develop @ cab419a)
   parses each file of a download and imports it for its own episodes.
   - **Which path.** An acquisition of several items whose transfer holds
     several content videos takes the per-file path. Content videos exclude
     samples, using the existing sample rules unchanged. Other transfers use
     the single-file path: one item (a movie, a single episode) or one video (a
     multi-episode file) imports its largest video as the file of every item.
     This matches upstream, which uses the release's own reading when a
     download has one video. There is a safety exception to both paths:
     a video whose own selected claim reads as a whole season is refused
     before placement, so it supersedes no existing file. This follows
     Sonarr's `FullSeasonSpecification` (2b39049e); explicit multi-episode
     names such as `S01E01E02` remain valid.
   - **Matching.** The module reads each file's name; its path below the
     transfer folder is used only when the name parses to nothing. The
     narrowest claim the module prefers gives the file's items, so core never
     names an episode.
   - **Rejections.** A file is rejected, with the reason recorded, when:
     - nothing matches it, or only its folder matches it and that reading is
       the whole release (a featurette in a season folder). A file whose own
       name covers every requested item (`S01E01E02`) is that file;
     - it names an item outside the acquisition ("… was not found in the
       grabbed release");
     - its items were already imported from an earlier file. Files are taken
       in item order, the larger first;
     - any of its items' present files is at least as good
       (`_not_an_upgrade`). This refuses the whole file, as upstream does.
   - **Recording.** Each placed file is named by the naming in force for its
     own items. It becomes the file of those items only, and only a replaced
     item's old file is superseded. Each file raises its own
     `ImportCompleted`, as upstream raises `EpisodeImportedEvent` per file.
   - **Partial imports.** These rejections are final. When some files were
     placed and the rest were rejected, the acquisition is imported. Its
     message carries upstream's warning ("one or more items expected in this
     release were not imported or missing from the release: …") and each
     rejection.
     - **Divergence from upstream.** Upstream keeps such a download in its
       queue as import-blocked, so its missing episodes stay covered by the
       queue until someone acts. Solarr settles the acquisition instead. The
       items without a file keep their present file and become wanted
       immediately: the next sweep, RSS sync or search may grab them.
   - **Placement failures retry.** A file that could not be placed (disk full,
     permission, a destination recorded for another title or item) says
     nothing about the release. The acquisition stays grabbed, with an
     "import incomplete, retrying: …" message, and its items stay live, so no
     search grabs them meanwhile. Files already placed are recorded. The next
     poll imports again and places what is missing. A retry announces only
     the files it newly placed.
   - **Nothing placed.** When no file was placed and nothing failed to place,
     the acquisition fails and its release is blocklisted. The one exception is
     a person's grab refused only as no upgrade, which just fails (ADR-0046,
     amended 2026-12-25).

## Alternatives

- **Keep exact-scope acceptance and request whole seasons more often.** A
  household rarely wants every episode of a season, and a partly held season
  would never take a pack.
- **Grab several releases per search, as upstream does.** That changes the
  one-acquisition-per-operation contract (ADR-0044). The per-episode fallback
  gets the same outcome for the compat searches.
- **Read caps in every bounded search.** This was the first cut. A bounded
  search runs the adapter in a fresh process, so it fetched caps on every
  structured query. That doubles the request count against usenet API quotas,
  and a caps failure failed the search. The host now keeps the answer (Decision
  3). The answer is only in memory and is read again after a restart, so the
  plugins still hold no durable state (ADR-0018 Decision 4).
- **Fetch caps in `probe()`.** The host probes only when a person tests or
  saves an instance, so the caps would be stale or absent for most searches.

## Consequences

- Season searches send `t=tvsearch` with ids and `season`, and packs are
  found and grabbed for partial seasons without replacing a better covered
  file.
- **Deploy order.** Season searches must not deploy without Decision 9.
  Before Decision 9, the import placed a pack's largest video as the file of
  every acquired episode and removed their older files as superseded. Packs
  were already grabbed by RSS and the whole-season compat search before
  season searches. A host that ran an earlier build may therefore hold episodes
  recorded with one shared pack file. To check for them read-only, query the library database read-only for episodes
  whose recorded file is shared with another episode (for example with
  `sqlite3 -readonly library.db`).
  A genuine multi-episode file is also listed and needs no repair.
- The missing-search sweep, the native Wanted search and the upgrade loop still
  search one item at a time. They search episodes, take a pack only by
  someone's choice, and refuse one for a single episode.
- Daily and anime series keep `SxxEyy` queries and season/episode parameters.
  Upstream's dated (`season=yyyy&ep=MM/dd`) and absolute searches are not
  modelled. TVmaze and TVRage ids are not stored, so they are never sent.
- `AllowSeasonPackWithoutAllEpisodesAired` is not modelled: `develop` has no
  such override, and Solarr has no release profiles.

## Amendment (2026-11-11)

Upstream's v5 prerelease line accepts multi-season packs by a person's choice
(Sonarr #8938, closed by #9075 on 2026-11-03; `develop` at v5.0.0.2941). The
latest stable release, v4.0.20.3014, and the 4.0.19.2979 the compat surfaces
emulate still refuse them outright. Solarr follows v5 natively now
(maintainer decision); `/sonarr/api/v3` has no release search or grab route,
and its queue already lists one row per episode, so no compat shape changes.

1. **Grab.** A claim spanning several seasons moves from the TV module's
   `claim_mismatch` to its `claim_refusal`: RSS and automatic search refuse
   it ("a pack of several seasons is not grabbed automatically; grab it from
   a manual search to import every season", after v5's
   `MultiSeasonSpecification`); a manual grab acquires every covered episode.
   The specials-pack mismatch stays. Because that grab also takes the other
   seasons' episodes, unmonitored or already downloading ones included, the
   refusal names those too (Decision 6's reasons after the pack's), as
   upstream's interactive search lists every rejection; the
   import-time upgrade checks still apply to each.
2. **Import guards first** (v5 `MultiSeasonPackSpecification`). A new
   optional protocol, `ImportScopedModule.import_refusal(requested, own,
   folder)`, lets the media module refuse one video of a completed transfer;
   core passes the reading of the video's own file name (none when only its
   folders name it) and the name of its folder, and names no media type. For
   a transfer whose requested episodes span several seasons the TV module
   refuses a video whose own name states no season (a bare name, a folder-only
   reading, or a mini-series `Show.E05` read as season 1); an absolute-only
   number counts as a season only in an absolute-numbered series, and is
   refused when it maps out of the season its `Season N` folder names.
   Refused videos are reported and replace nothing; the episodes stay wanted.
   Solarr has no scene seasons, so the folder check compares TVDB seasons.
3. **One video is the file of what its own name names.** A single-video
   transfer whose name reads as items other than the release's goes through
   the per-file import (each video its own items' file, refusing items the
   grab did not cover), as upstream's `MatchesGrabSpecification` does, rather
   than becoming the file of every item the release covered. This also
   applies to single-season grabs; a video whose name says nothing still
   becomes the release's file as before.

   *Amended 2026-12-25:* the transfer's only video is still the release's file
   when its name numbers the same episode absolutely.
   `ImportScopedModule.restates_grab` answers that: for a series, the
   release states one season and its episode numbers, and the file states the
   same numbers absolutely under a title naming that season (`Show S02E11`
   holding `Show 2nd Season - 11`, where that whole title is an alias and 11
   would read as S01E11). Upstream's
   `AggregateEpisodes` (Sonarr `develop`, read 2026-12-25) prefers the
   release's numbering over any absolute one in a transfer's only file; Solarr
   also requires the numbers and the season to agree, so a file of another
   episode is refused. The videos of a pack keep their own reading: an alias
   scoped to its season (ADR-0075) places those.
4. **Layout.** Items no one file can hold have no single import layout; the
   acquisition keeps the first item's, and every video is named on its own at
   import.

Not ported: v5 marks the download imported only once every episode is
(Solarr marks a pack imported with a note naming what was not, as for one
season); the `MultiSeasonPack` release type for custom formats (#9073); and
per-season scene mapping (#9072), which waits for series-level scene mappings
(per-episode scene numbering is ADR-0077).
A failed pack's replacement search covers its items, which the TV module
already queries one season at a time.
