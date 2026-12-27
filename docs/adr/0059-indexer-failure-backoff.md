# ADR-0059: Indexer failure back-off

Status: accepted (2026-10-11).
Builds on: ADR-0049 (diagnostics and health checks), ADR-0055 (scheduled
host tasks and the sweep's outage rule), ADR-0057 (RSS sync), ADR-0018
(plugin instances).

## Problem

Solarr asks every enabled indexer on every search and every RSS pass, however
often it has just failed. On a production trial four of nineteen
Prowlarr indexers (Tokyo Toshokan, Torrent Downloads, Torrentsome,
Torrenttip) hit the 30 s budget on nearly every search: 146 warnings, and a
fan-out slot held for the full budget each time. ADR-0049 recorded
that Solarr had no provider back-off. Sonarr and Radarr back off a failing
indexer and say so in a health check.

## Upstream behavior (verified 2026-10-11)

Sonarr `develop` @ `cab419a` (Radarr shares the code):

- `ThingiProvider/Status/ProviderStatusServiceBase.cs`: a status row per
  provider holds `EscalationLevel`, `InitialFailure`, `MostRecentFailure` and
  `DisabledTill`. `RecordFailure` sets `MostRecentFailure`; at level 0 it sets
  `InitialFailure` and level 1 without escalating; otherwise it raises the
  level by one, capped at the last period. `DisabledTill = now + period(level)`
  unless still inside `MinimumTimeSinceInitialFailure`. During the first
  `MinimumTimeSinceStartup` (15 min) a failure does not escalate and
  `DisabledTill` is capped at `now + Periods[2]` (5 min). `RecordSuccess`
  does nothing at level 0, otherwise lowers the level by **one** and clears
  `DisabledTill`. A deleted provider's row is deleted.
- `EscalationBackOff.Periods`: 0, 1 min, 5 min, 15 min, 30 min, 1 h, 3 h,
  6 h, 12 h, 24 h.
- `IndexerStatusService` keeps the base defaults (no initial-failure grace,
  all ten levels). `DownloadClientStatusService` sets a 5 min initial grace and
  caps at level 5 (1 h).
- `Indexers/HttpIndexerBase.cs` records success after each fetched request and
  a failure for every error, including timeouts (`TaskCanceledException`);
  DNS and connect failures call `RecordConnectionFailure` (no escalation);
  HTTP 429 and request-limit errors pass the `Retry-After` as a minimum
  back-off.
- `IndexerFactory.RssEnabled`, `AutomaticSearchEnabled` and
  `InteractiveSearchEnabled` all filter blocked indexers by default
  (`Temporarily ignoring indexer … till … due to recent failures`, debug).
  `ReleaseSearchService.Dispatch` uses the interactive or automatic list, so
  **interactive search also skips** a blocked indexer.
- `IndexerFactory.Test` records success or failure for a saved definition.
- `HealthCheck/Checks/IndexerStatusCheck.cs`: enabled indexers joined with
  blocked statuses whose `InitialFailure` is within the last six hours; none
  is healthy, all is an error ("All indexers are unavailable due to
  failures"), some is a warning naming them ("Indexers unavailable due to
  failures: …").

## Decision

1. **Durable status.** Migration `0030_provider_status` adds one additive
   table, `provider_status`, keyed on plugin kind and instance key, with the
   four upstream fields. Rows exist only after a first failure, so existing
   hosts start with every indexer healthy. `ProviderStatusStore` reads and
   writes it; `ProviderStatusService` (`solarr/provider_status.py`) ports
   `ProviderStatusServiceBase` exactly, including the startup grace and the
   decrement-by-one success. Statuses are cached in memory, so a success at
   level 0 (nearly every call) costs no query; the instance name for a log
   line is read only when the status changes. A change is written after the
   cache is updated, outside the cache lock, newest status last, and **best
   effort**: a failed write ("database is locked" on a shared host) is a
   warning, never an error in the search or feed read that reported the
   outcome, and the next change of that status writes it again.
2. **Who records.** `IndexerService` owns the status service and exposes
   `blocked`, `record_success` and `record_failure`. Automatic and
   interactive search (`AcquisitionService._assess`) records one outcome per
   indexer per search, as upstream records once per `FetchReleases`: a
   failure when the plugin raises, or when a query times out before the
   indexer answered any query of this search with its own budget (30 s, or its
   longer timeout: ADR-0067) as the
   binding limit; otherwise a success if it answered. A query cut short by
   its search operation's deadline, or one that ran out of the shared budget
   after earlier queries answered, is not the indexer's fault. RSS sync
   records each feed read's outcome the same way. Plugin errors carry no connect-versus-HTTP distinction or
   `Retry-After`, so every failure escalates (no `RecordConnectionFailure` or
   minimum back-off); this is the one deliberate simplification.
3. **Who skips.** Automatic search, interactive search (as upstream), RSS
   sync and therefore the sweep leave out indexers whose `disabled_until` is in
   the future. Judging releases an RSS pass already read does not consult the
   back-off. A backed-off indexer still counts as eligible and is listed as
   unavailable, so a search where every eligible indexer is backed off or
   failing returns `all eligible indexers unavailable: …` (each backed-off
   key followed by `(backed off until …)`), which the sweep
   treats as an outage and halts on (ADR-0055). One indexer backed off among
   others that answer is no outage.
4. **Recovery.** A success lowers the level and lifts the disable. A
   saved-indexer test through the native API (`POST /api/v1/indexers/test`
   with `instance_key`) records its result, as `IndexerFactory.Test` does.
   Removing an indexer deletes its status.
5. **Health and API.** Diagnostics gain a live host component,
   `host:indexer-status` ("Indexer availability"), computed like
   `IndexerStatusCheck`: OK when no enabled indexer is backed off, a warning
   naming the backed-off ones, an error when all are. **Departure from
   upstream:** `IndexerStatusCheck` only names an indexer whose
   `InitialFailure` is within six hours, so an indexer failing for a day
   drops out of the check while still skipped. Solarr names it for as long
   as `disabled_until` is in the future. Decided for the maintainer's dogfood,
   where Solarr is the sole manager: with upstream's rule health could read
   green while every search answers "all eligible indexers unavailable". When more
   than one distinct backed-off indexer was synced from the same Prowlarr, the
   message stays the same and the guidance code becomes `indexers-shared-source`,
   which the client words as "check Prowlarr first". Synced instances share the
   address before their Prowlarr number, and the series and movie entries of one
   indexer share the whole address, so they count once. The guidance does not name a
   challenge solver as the cause: Prowlarr answers a search with the same `429`,
   "Indexer is disabled till … due to recent failures", whether a solver or the site
   failed (`NewznabController.cs`, read 2026-12-27). `GET /api/v1/indexer-status`
   lists each indexer with a non-zero level: key, name, whether it is skipped now,
   level, initial and most recent failure, and `disabled_until`.
6. **Log.** One warning when an indexer starts failing (`indexer 'X' is
   failing and is skipped until …`) and one info line when it answers again;
   escalations and each skip are debug lines. The per-call failure warning
   from search and RSS is unchanged, but a backed-off indexer is no longer
   asked, so those warnings fall from one per search to one per back-off
   period.

Download clients are not wired in this change. The table and service take a
kind and upstream's client parameters (5 min initial grace, level cap 5),
but which `_transfer` and status-poll errors are the client's fault rather
than the release's needs its own decision; the host already logs client
outages as transitions.

## Alternatives

- **Reset to level 0 on any success.** Simpler, but a flaky indexer would
  never escalate past a minute; upstream decrements by one.
- **In-memory only.** A restart would forget a day-long back-off and retry
  four dead indexers on the first pass; the startup grace exists upstream
  precisely because statuses survive restarts.
- **Fields on every plugin instance payload.** Would change the shared
  instance response for all five kinds; a dedicated status resource mirrors
  upstream's `indexerstatus` and leaves the others alone.
- **Interactive search asks blocked indexers.** Upstream does not, and a
  person waiting on a search gains nothing from four certain 30 s timeouts.

## Consequences

- On the deployed library the four timing-out indexers are asked at most once
  per back-off period (1 min, then 5, 15, 30 min … up to 24 h) instead of on
  every search and RSS pass, and the System page shows a warning naming them.
- Unlike upstream, the health check keeps naming an indexer for the whole
  back-off, however long ago its failures began, and stops once the back-off
  lapses even before the indexer next answers.
- A compatibility `/api/v3/indexerstatus` resource is not added here; it is
  a follow-up if a client Solarr serves turns out to read it.
