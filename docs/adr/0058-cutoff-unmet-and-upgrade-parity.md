# ADR-0058: Cutoff unmet and upgrades follow upstream

Status: accepted (2026-10-11), amended 2026-10-11.
Amends: ADR-0022 Decision 5 (the cutoff-unmet query), ADR-0055 Decision 6
(sweep eligibility), ADR-0057 (RSS wanted items).

## Problem

On the production cutover Solarr listed 1,430 cutoff-unmet items where Sonarr
shows 411 and Radarr 10. Almost every imported profile has "Upgrades Allowed"
off. Solarr's cutoff test ignored `upgrade_allowed` and required the
custom-format cutoff score as well as the cutoff quality, so a file the
household is keeping was listed as wanting an upgrade, counted on the home
page and searched by the missing-search sweep. A score shortfall was reported as "the
present Bluray-1080p file is below the cutoff" (538 times on 720p/1080p
profiles), naming the wrong cause. Separately, a profile without upgrades
still let any release replace a present file whose quality the profile does
not list.

## Upstream behavior (verified 2026-10-11)

Sonarr `develop` @ `cab419a`, Radarr `develop` @ `2c205ed`:

- Wanted → Cutoff Unmet (`EpisodeCutoffService.EpisodesWhereCutoffUnmet`,
  `MovieCutoffService.MoviesWhereCutoffUnmet`, with
  `EpisodeRepository`/`MovieRepository.BuildQualityCutoffWhereClause`): items
  with a file whose quality is among the profile's items before the cutoff,
  where the cutoff is `profile.Cutoff` when `UpgradeAllowed` and
  `FirststAllowedQuality()` otherwise. Quality only: the custom-format score
  is not consulted. Sonarr excludes season 0. The API filters monitored
  (`CutoffController`); `CutoffUnmetEpisodeSearch` searches the same list.
- Automatic grabs: `UpgradeDiskSpecification` rejects when
  `UpgradableSpecification.CutoffNotMet` is false; that adds the format score
  (`CutoffFormatScore` when upgrades are allowed, `MinFormatScore` when not)
  to the quality test. `UpgradeAllowedSpecification` (`IsUpgradeAllowed`)
  rejects any quality or format improvement over an existing file when the
  profile disallows upgrades; only a revision (proper/repack) upgrade passes.

## Decision

1. **Wanted, home counts, `/cutoff-unmet`, the library cutoff filter and the
   sweep** use `DecisionPolicy.cutoff_shortfall(file)`: quality alone, the
   cutoff being the profile's when it allows upgrades and its lowest allowed
   group when it does not. Solarr profiles list only allowed qualities, so a
   disallowed quality is unmet only when the registry ranks it below the
   cutoff group's lowest member, standing in for upstream's profile order
   (a 2160p file in a 1080p profile is no longer "wanted"). Under a profile
   without upgrades the only present files listed are those whose quality
   the profile does not allow and ranks below its first allowed group, or
   that the registry does not know, as upstream lists them; the sweep skips
   every present file under such a profile (`UpgradeCandidate.upgradable`),
   since no grab may replace it.
2. **RSS sync** uses `UpgradeService.monitored_upgradable()`: the same items
   plus, under a profile that allows upgrades, files at the cutoff quality
   below the cutoff format score (`cutoff_shortfall(file, formats=True)`), so
   it still grabs the format upgrades upstream's RSS grabs.
3. **Reasons name the cause:** "the present X file is below the cutoff",
   "the present X file is not allowed by the profile and ranks below the
   cutoff", or "the present X file scores N, below the M cutoff format
   score" (RSS only).
4. **A profile without upgrades never replaces a present file**
   (`DecisionPolicy._upgrade_refusal`), whatever the file's quality, as
   `UpgradeAllowedSpecification`, except with a proper or repack of its
   quality (Amendment, Decision 6).

## Amendment (2026-10-11)

Verified against Sonarr `develop` @ `cab419a` (`main` agrees) and Radarr
`develop` @ `f5ccd1c`:

- `EpisodeService.EpisodesWithoutFiles` calls the repository with
  `includeSpecials: true`; `EpisodesWithoutFilesBuilder` keeps episodes whose
  `AirDateUtc` plus the series runtime has passed (a null air date never
  passes). `EpisodeCutoffService.EpisodesWhereCutoffUnmet` passes
  `includeSpecials: false` (season 0 out) and no air-date bound.
  `MissingEpisodeSearch` and `CutoffUnmetEpisodeSearch` search the same lists.
  So Sonarr's Missing **includes** specials; only Cutoff Unmet leaves them
  out. Radarr's `MoviesWithoutFiles` has neither bound.
- `UpgradableSpecification.IsRevisionUpgrade`: the same quality with a
  greater `Revision` (`Revision.CompareTo`: REAL count, then version).
  `QualityCutoffNotMet` is true for it, `IsUpgradeAllowed` returns true for
  it before reading `UpgradeAllowed`, and `IsUpgradable` accepts it before
  the upgrades-allowed, cutoff and format-score tests (with the default
  `DownloadPropersAndRepacks`, which Solarr has no setting for).
- `QualityModelComparer` compares by the profile's own index, and an
  upstream profile holds every quality, allowed or not; so an unlisted
  present quality is placed by profile order, never skipped.
- `RepackSpecification` (search and RSS): a release whose revision is a
  REPACK and a revision upgrade is rejected when either release group is
  unknown or the two differ (case-insensitive); a PROPER is not checked.
  `RssSync/ProperSpecification` (RSS only, `searchCriteria == null`): a
  revision upgrade is rejected when the file's `DateAdded` is before
  `DateTime.Today.AddDays(-7)`. Both are skipped under
  `DownloadPropersAndRepacks = DoNotPrefer` and refuse under `DoNotUpgrade`.
- `IsUpgradable` refuses a same-quality lower revision (`BetterRevision`)
  before comparing scores. The import `UpgradeSpecification` refuses a lower
  quality, a lower revision, or a lower format score at the same quality,
  with no exception for a revision upgrade: upstream's gate can grab a
  proper its import then refuses. Upstream leaves that download in its
  queue, import blocked, and `QueueSpecification` keeps RSS from grabbing it
  again.

Decisions:

5. **Wanted lists leave out what the media type's upstream leaves out.** A
   module may implement `WantedScopedModule.wanted_exclusions(target, today)`,
   returning item keys not listed as missing (`unreleased`) and not listed as
   cutoff unmet (`no_cutoff`). The TV module leaves out missing episodes not
   yet aired (dated today or later, or undated in a series that dates its
   episodes, as the missing-search sweep already decided, so an imported catalog
   stored without dates still lists what it misses) and specials below the
   cutoff; missing specials stay listed, as upstream. The movie module lists
   everything, as Radarr. `UpgradeService.cutoff_unmet` applies it by default,
   so Wanted, the home counts, `/cutoff-unmet`, the upgrade run and the sweep
   agree; the library cutoff filter applies `no_cutoff` too. A target's detail
   page and RSS sync ask with `listed=False`: they still see every item. No
   core code names a season.
6. **A proper or repack of the present quality passes the cutoff and the
   upgrade setting** (`_upgrade_refusal`), with or without upgrades and
   whether or not the cutoff is met, subject to `revision_bar` and one
   further rule:
   - a REPACK only from the present file's release group, read from its
     retained release title; never when either group is unknown;
   - from RSS sync, only of a file added since midnight UTC seven days ago
     (`feed_since`); a file of unknown age is old;
   - never one scoring below the present file. Upstream's gate does not ask
     this, but its import refuses it and Solarr's import refuses it too
     (`_not_an_upgrade`); refusing at the gate keeps the two in agreement, so
     no release is grabbed that cannot import.
   A same-quality lower revision is refused before scores are compared. One
   revision order, upstream's `Revision.CompareTo` (REAL count, then
   version), serves the gate, the ranking (`ReleaseGrade.ordering`) and the
   import check (`revision_key`). Solarr has no
   `DownloadPropersAndRepacks` setting; it behaves as upstream's default.
7. **A present file the profile does not list is a bar, by profile order.**
7. **A present file the profile does not list is a bar, by profile order.**
   With upgrades allowed, the registry's order stands in for upstream's
   profile order (`_ranks_below`, as Decision 1): such a file at or above the
   cutoff group refuses every release, and below it refuses a release whose
   group does not rank above it. A quality the registry does not know is
   still no bar. Search judges every present file of the requested items, not
   only the ones the profile grades, as upstream checks every episode file; a
   file shared by several items is judged once.
8. **RSS sync judges a revision only where one can pass.**
   `monitored_upgradable` lists every other monitored present file as a
   revision-only candidate, and RSS sync admits a feed release for one only
   when its revision is higher and `revision_bar` passes. Any other release
   never reaches a judgement, so a pass costs what it did before.
9. **A finished download every item's import refuses fails; an automatic
   one is also blocklisted** (`_ImportRefused`, through
   `_fail_and_block`). A failed acquisition frees its items, unlike
   upstream's import-blocked queue entry, so without the entry the next RSS
   pass or sweep grabs the same release again. A person can unblock it
   (ADR-0046). An acquisition a person grabbed (`AcquisitionRecord.manual`,
   set by an interactive grab and stored by migration 0032; earlier
   acquisitions read as automatic) only fails with the reason: no automatic
   pass repeats it, and blocking what they chose is theirs to decide.
10. **Item files record when they were added** (`ItemFile.added`, migration
    0032, always time-zone aware). An acquisition's import and a reviewed
    import stamp it; the Sonarr/Radarr importer carries upstream's
    `EpisodeFiles`/`MovieFiles.DateAdded`, so a cut-over library keeps its
    files' real ages; a write without it (a rename, a rescan) keeps the
    stored instant. The migration dates a file by its acquisition's latest
    recorded `imported` transition, through a new index on
    `acquisition_history.acquisition_id`, and leaves every other file
    undated, which RSS sync treats as old: a guessed instant would read like
    a measurement.

## Alternatives

- **Keep the score in the Wanted list.** It is what ADR-0022 chose, but it
  lists work upstream never shows and the sweep then spends indexer queries on
  files no grab may replace.
- **Store upstream's full profile order, disallowed qualities included.**
  Exact for imported profiles, but a model and importer change for an edge
  case the registry order already approximates.

## Consequences

- The production Wanted list should drop to roughly upstream's counts once
  duplicates from mixed providers are repaired; remaining differences are native titles
  Sonarr/Radarr do not hold, an episode dated today (Solarr stores no air
  time) and undated episodes of an undated imported catalog.
- RSS sync takes propers and repacks of recent files, as upstream does;
  files a reviewed or library import recorded before migration 0032 get
  none from RSS, only from a search.
- An automatic download refused at import is blocklisted where upstream
  leaves it in the queue for a person: a later better release is still
  grabbed.
- The Wanted lists' season-0 and unaired gaps the dogfood report suppressed
  are closed; its `--show-known-gaps` filter is retired.
- The import-time check (`_not_an_upgrade`, ADR-0040) still treats an
  unlisted present file as no bar; upstream's import `UpgradeSpecification`
  compares it by profile order too. A search no longer picks such a release,
  so only a manual grab reaches it.
- The sweep and RSS no longer search or grab for present files whose
  profile allows no upgrades; Wanted still lists the ones upstream lists.
- `meets_cutoff` keeps its meaning (quality and format score against the
  profile's cutoff) for the upgrade gate, which runs only when upgrades are
  allowed.
