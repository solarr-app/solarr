# ADR-0055: Scheduled host tasks and the periodic missing/cutoff search sweep

Status: accepted (2026-10-11). The scheduler is shared
with RSS sync (ADR-0057) and catalog refresh (ADR-0056).
Builds on: ADR-0022 (upgrade loop), ADR-0040 (acquisition monitor),
ADR-0049 (diagnostic log), ADR-0051 (operation guarantees).

## Problem

A monitored item that is missing, or below its profile's cutoff, is searched
only when someone asks: `POST /api/v1/upgrades`, a compat
`MissingEpisodeSearch`, or the search after an add. During a production trial
Solarr is the only manager, so an episode that aired after the add, or a movie
that had no release yet, is never fetched and nothing says so
(monitoring review R07: monitored missing or unmet items are never searched again).

Upstream does not do this. Sonarr and Radarr rely on RSS sync for new posts and
leave missing or cutoff-unmet items to a manual "Search all" so that indexer
API limits hold. The maintainer chose on 2026-10-10 to depart from that on the
native host: a monitored item is searched again periodically until it meets
its cutoff. Compat surfaces are unchanged.

Solarr also has no general scheduler. Its loops (acquisition monitor, health
monitor, search watchdog) are each a thread with an in-memory interval, so a
restart re-runs them at once and nothing records when they last ran. RSS sync
and catalog refresh need the same "run every N, survive restart" shape.

## Decision

### Scheduled host tasks

1. One `TaskScheduler` (`solarr.scheduler`) owns periodic host tasks. Each task
   has a stable key, an interval read on every tick (so a settings change
   applies without restart), an enabled check and a callable. One daemon
   thread runs due tasks one at a time, so a task never overlaps itself or
   another task. A long pass delays the next task rather than racing it; each
   task bounds its own pass (the sweep by its budget).
2. A task's last start, last finish and one-line summary are stored in the
   `scheduled_tasks` table (migration `0028_scheduled_tasks`). A task is due
   when it never ran or `last_started + interval <= now`. After a restart the
   schedule continues from the stored time instead of running every task at
   once. A pass interrupted by shutdown keeps its start time; its unfinished
   items are simply still due next pass.
3. A task that raises is logged at ERROR with its key and counted as run, so a
   persistent failure repeats once per interval, not in a tight loop.
4. The scheduler starts only when `create_app` receives
   `scheduled_tasks=True`, which `solarr serve` passes. Tests opt in the same
   way they opt in to the health monitor. Shutdown asks a pass to stop
   between items before the job service closes, and joins the thread after
   the job service has drained the search in flight. A pass cut short by a
   killed process is marked "interrupted by host restart" at the next start.

### Missing/cutoff search sweep

5. Task key `search.sweep`. Settings (host settings, no migration):
   `search_sweep.enabled` (default on), `search_sweep.interval_hours`
   (default 6, 1–168) and `search_sweep.budget` (default 25 items, 1–500).
   The defaults cap a pass at the 25-search bound compat bulk searches already
   use and stay near 100 item searches a day.
6. **Eligible items** are `UpgradeService.monitored_cutoff_unmet()` (target
   and item monitored, no file or below cutoff; the cutoff is upstream's
   quality-only one, [ADR-0058](0058-cutoff-unmet-and-upgrade-parity.md)), minus:
   - items with a live (`grabbed`) acquisition, so no duplicate of an
     in-flight transfer starts;
   - unaired items: an item the module dates (`ItemPresentation.dated`) is
     eligible once its date is before today (UTC), as compat `_aired`
     decides. In a target where the module dates any item, an undated item is
     treated as not yet announced and skipped. A target with no dated item
     (movies today) is eligible as a whole. This keeps the check media-blind;
     ADR-0060 owns a movie availability gate.
7. **Order and budget**: due items are taken never-searched first, then most
   recently dated first, undated last, then by target and item key. A pass
   searches at most `budget` items, one acquisition each, through the normal
   automatic search (`AcquisitionService.start`), so profile, size, blocklist,
   claim and search-reservation rules are the same as for any automatic
   search. A pass stops early when an answer says no indexer answered (the
   compat bulk search's rule), so an indexer outage does not spend the backoff
   of every item.
8. **Per-item backoff** is stored in `search_sweep_items` (target, item,
   attempts, last searched, the item's date when searched, next due). After a
   search that grabbed nothing, the item is next due 1 day, 3 days, then
   7 days after each attempt, and weekly from then on. A grab (a new or reused
   transfer) clears the row, as does a changed item date; an item that leaves
   the eligible set (filed at cutoff, unmonitored, removed) loses its row. A
   search that fails after it started (an indexer or plugin error, the search
   deadline) counts as an attempt, so a failure that repeats backs off rather
   than taking the front of every pass. A search refused because another
   search holds the item (`SearchBusyError`), or cancelled before it ran,
   does not count. When a release is accepted but no download client takes
   it, the pass stops without counting the attempt: the item can be fetched
   once the client answers, and later items would only repeat the refusal.
   *Amended 2026-12-25 (issues #10, #11):* that holds only when the client is
   at fault. A release whose own download link fails, or returns no usable
   file, is recorded as `SearchFailure.RELEASE_NOT_FETCHED`. It counts as an
   attempt, so its item backs off, and the pass goes on. An adapter that
   fetches releases itself says so by raising the contract's
   `ReleaseFetchError`; every other failed add still stops the pass. An add
   the client never answered (`uncertain`) counts for its own item and also
   stops the pass, so a hung client does not spend every item's backoff.
   *Amended 2026-12-27 (issue #67):* a search whose chosen release cannot be
   fetched tries its next acceptable release, best first, until one starts,
   as upstream's `ProcessDownloadDecisions` does. `RELEASE_NOT_FETCHED` means
   the links of all it tried failed.
   - Only a failed link moves on. A client that refuses or never answers ends
     the search as before, and counts against no release. Upstream would go on
     to a release of another protocol.
   - Nothing is remembered about a release. The next search tries the best one
     first again, so an HTTP 429 or a timeout never rules it out. Blocklisting
     would; a timed skip needs stored state and an expiry to get right, and
     still costs the item one search.
   - Downloads from one host are 2 seconds apart within a search, as in
     upstream's `DownloadService`. After five failed links from one indexer the
     search asks it for no more, where upstream's loop has no limit: an indexer that
     is down or limits downloads would otherwise be asked for every release it
     listed, for every item of a sweep. Other indexers' releases are still tried.
   - Another release is tried only while the operation has time for a whole
     add, so the known outcome is recorded instead of an uncertain one.
   - Each next release is judged again first, since a person may have grabbed
     the items meanwhile, and is skipped when no client takes its protocol.
   - The releases that could not be fetched are listed with the acquisition's
     refused releases, each with its reason.
9. **Logging**: each pass logs one INFO line under `solarr.search_sweep`
   naming items searched, grabbed, answered with no releases, answered only with
   refused ones, without an eligible indexer, skipped and still due. The
   per-item "automatic search for …" line the sweep's searches would add is
   logged at DEBUG for sweep searches, so a 25-item pass is one Events line
   plus the grab lines that already name each release. Manual and compat
   searches keep their INFO line.
   *Amended 2026-12-26 (issue #32):* a sweep search that found releases and
   accepted none logs its line at INFO. That line alone says what refused them
   and which came closest; the acquisition's message stays short.
10. **Surfaces**: `GET`/`PUT /api/v1/settings/search-sweep` (read:
    `library.read`; write: `settings.manage`) return the settings with the
    last pass's start, finish and summary and the next due time. Settings
    gains an **Automatic search** section for them.

## Alternatives

- **Run `UpgradeService.run` on a timer.** Searches every unmet item each time,
  including unaired episodes, with no backoff: a 2,000-item backlog would cost
  2,000 searches per pass.
- **Upstream parity (no sweep, RSS only).** Rejected by the maintainer: an item
  missed by RSS, or posted before the add, is never retried.
- **Reuse `JobService` jobs as the schedule.** Jobs are deliberately not
  replayed after restart (ADR-0040, ADR-0051) and the generic lane has one
  worker that a long pass would hold; a separate small table records only
  when a task last ran.
- **Per-task threads.** Simpler isolation, but RSS and sweep searches would
  compete for indexer limits at the same moment; one runner serializes them.

## Consequences

- The native host now searches on its own. A large library's backlog drains
  at `budget` items per interval; a user can turn the sweep off or narrow it.
- Indexer load is bounded by budget × interval plus the bounded alternate-title
  queries per item (ADR-0054).
- RSS sync and catalog refresh register their tasks on the same scheduler and table.
- The unaired rule depends on modules dating items; a module that never dates
  items is swept item by item from the add onward.
