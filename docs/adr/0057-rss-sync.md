# ADR-0057: RSS sync

Status: accepted (2026-10-11).
Problem: monitored items are never acquired automatically.
Builds on: ADR-0055 (scheduled host tasks), ADR-0044 (durable search
operations), ADR-0034 (manifest capabilities), ADR-0018 (plugin contract),
ADR-0056 (catalog refresh).

## Problem

A monitored item is acquired only when a search runs: a person's, the search
after an add, or the missing-search sweep (ADR-0055) every few hours. Upstream's main
way to
catch a new post is RSS sync: every few minutes each indexer's recent-releases
feed is read and any release a wanted item needs is grabbed. Solarr cannot do
that. `IndexerQuery` requires a non-blank query, so a plugin cannot be asked
for its feed, and the host has no pass that judges unrequested releases.

## Upstream behavior (verified 2026-10-11)

Sonarr `develop` @ `cab419a`, Radarr `develop` @ `2c205ed`:

- `RssSyncCommand` runs every `RssSyncInterval` minutes: Sonarr default 15,
  Radarr 30; 10–120, 0 disables. Each indexer with `EnableRss` is read.
- Newznab/Torznab RSS is a search without `q` (`t=tvsearch`/`t=movie`, the
  indexer's categories, `extended=1`), paged until a release already seen.
- `DownloadDecisionMaker` parses each release, maps it to the series/movie
  and items it names, and applies the same specifications as automatic
  search (monitored, profile, upgrade, size, blocklist, already queued).
  `ProcessDownloadDecisions` grabs the best accepted release per item set.
- One summary line per sync ("RSS Sync Completed. Reports found: N, Reports
  grabbed: M").

## Decision

1. **Plugin contract.** `solarr_plugin_api` gains `FeedRequest(categories=(),
   limit=100)` and a `@runtime_checkable` `FeedIndexer` protocol:
   `recent(request: FeedRequest, timeout: float) -> tuple[Release, ...]`.
   An instance is used for RSS when its manifest declares the `"rss"`
   capability (ADR-0034 Decision 1) and its adapter implements `FeedIndexer`.
   The change is additive; the contract version stays 1, as with
   `DeadlineAwareIndexer`.
2. **Built-ins.** The Newznab and Torznab adapters declare `"rss"` and read
   one page: `t=search`, no `q`, `limit=100`, under the given deadline. One
   page per pass keeps a pass to one request per indexer; at the default
   interval a page of 100 covers what most indexers post in 15 minutes.
3. **Pass.** Task `rss.sync` on the ADR-0055 scheduler. Settings (host
   settings, no migration): `rss_sync.enabled` (default on) and
   `rss_sync.interval_minutes` (default 15, 10–120). Sonarr's default; one
   Solarr host serves both kinds.
   1. Read every enabled, running RSS-capable indexer, each under a 30 s
      deadline (longer for one given a longer timeout, ADR-0067), asking for the union of every media module's
      `feed_categories` (the Newznab category families its releases are
      posted under; the module states them, so core names no kind). A
      failing indexer is a WARNING; the pass continues.
   2. Resolve each release title against the whole library with the
      unscoped `ClaimCoordinator`, then the owning module's `select`, as
      manual import does. A release that claims no target, or whose
      preferred reading is ambiguous, is ignored.
   3. A release whose claims name more than one target is ignored. Keep a
      release only when every item of its preferred reading is wanted
      (`UpgradeService.monitored_upgradable()`: target and item monitored,
      no file, below cutoff, or below the cutoff format score where upgrades
      are allowed, [ADR-0058](0058-cutoff-unmet-and-upgrade-parity.md)), none
      is in a live acquisition, and the indexer's tags admit the target.
   4. Group the kept releases by (target, item set) and submit each group as
      a search operation (ADR-0044) carrying the releases as its candidates.
      The operation judges them exactly as an automatic search's results
      (claim, blocklist, profile, size), grabs the best, and reserves its
      scope like any search, so RSS never starts a second acquisition
      beside a manual, sweep or RSS search of the same items. A busy scope is
      skipped until the next pass. An operation carrying candidates never
      joins another operation and is never joined: either way the scope is
      busy, so RSS never waits on, or reports, a search it did not make, and
      no caller receives a verdict on releases it did not ask about. When
      every candidate is refused, no acquisition is recorded; the operation
      ends `no_result` without one. Larger item sets are judged first, and a
      group overlapping items this pass already grabbed is skipped, so a
      season pack every item wants wins over its single episodes and the two
      are never both grabbed. The acquisition's own tag check admits any
      running indexer the target's tags allow, wherever its candidates came
      from.
   5. One INFO line per pass: releases read, indexers answered, groups
      judged, grabs. A grab has its own activity line; the per-operation
      search line is DEBUG (the sweep's `quiet`).
4. **Candidates live in memory.** The release list rides with the operation
   in process, like `quiet`. Like every search operation, one interrupted by
   a restart is marked interrupted at the next start and not re-run; the next
   pass reads the feeds again.
5. **Native API and UI.** `GET`/`PUT /api/v1/settings/rss-sync`
   (`library.read` / `settings.manage`) and Settings → Automatic search
   gain an RSS section with the last pass and next pass.

## Alternatives

- **Allow a blank `IndexerQuery`.** Smaller, but changes the meaning of every
  existing adapter's `search`, which assumes a query, and gives no capability
  to select on.
- **Grab inside the pass without a search operation.** Simpler, but bypasses
  the reservation that keeps a manual or sweep search from racing it.
- **Page back to the last-seen release.** Upstream does it; it needs
  per-indexer state and a release identity (`guid`, `pubDate`) that `Release`
  does not carry. Deferred until a missed post is observed.

## Consequences

- New posts for wanted items are grabbed within about 15 minutes.
- Movies are grabbed as soon as a release passes the profile, including
  before Radarr's minimum availability would allow; ADR-0060's trigger is now
  active.
- Prowlarr's per-indexer `enableRss` is not kept: an indexer synced with any
  capability on is enabled for every use, as before.
- Each pass costs one request per RSS-capable indexer.
- Each wanted item set a pass judges is its own search operation, so it
  reserves its items' scope as any search does. That costs a job and an
  operation per set: at 10,000 titles a pass over 100 feed releases (the
  `rss_sync` flow, about 90 sets, nothing grabbed) takes 4.0 s, under 1% of
  the 10-minute minimum interval (measured 2026-12-01 at `dfe967d`).
  Judging a pass in one decision pass, as upstream does, would need its own
  scope reservation; it waits until a pass is shown to delay other work.
