# ADR-0040: completed downloads are reconciled from the durable acquisition queue

- Status: accepted
- Date: 2026-08-25
- Scope: `solarr.acquisition`, host lifespan, download-client polling
- Builds on: ADR-0021 (download-client contract and import), ADR-0022
  (durable acquisition state), ADR-0035 (manual queue recovery)

## Context

Real-library dogfooding completed two qBittorrent transfers while both remained
`grabbed` in Solarr and absent from the media library. The adapter already
reported both as completed and the import operation already handled placement,
history, files and notifications, but nothing invoked it except a manual API or
UI action. One transfer contained a valid movie; the other contained only an
executable, so blindly treating client completion as successful import would
also have stated a false and unsafe library fact.

The generic job service is not the missing owner. Its records represent
bounded commands whose callables cannot be replayed safely after a restart.
Acquisitions already are the durable, restart-safe work records, and import is
idempotent. A second scheduler table would duplicate that state and create a
recovery problem the queue has already solved.

## Decision

1. The host runs one acquisition monitor. It reconciles immediately after the
   runtime and import-event subscribers are ready, then every 60 seconds. A
   cycle finishes before the interval begins, so cycles never overlap.
2. Each cycle snapshots the durable queue and invokes the existing
   `import_completed` operation for every `grabbed` record. A failure in one
   record is contained and cannot stop later records or the worker.
3. The acquisition service remains the only download-status and import state
   machine. A completed supported video imports through the existing atomic
   placement and event path; an incomplete transfer remains `grabbed`; an
   unavailable client leaves a retryable diagnosis; an invalid completed
   transfer becomes `failed`.
4. Invalid torrent data is retained. Automatic deletion, blocklisting and
   replacement search are separate policy with destructive and loop-prevention
   consequences; the existing explicit remove/delete and retry controls remain
   the recovery path.
5. Import and transfer removal share a service-local lifecycle lock. It covers
   external status/removal and file placement, but never takes the host-wide
   write lock around that IO. Manual and automatic actions therefore cannot
   import and delete the same transfer concurrently.
6. Persisted acquisition updates are value changes. Repeated identical client
   status does not append history or emit `AcquisitionUpdated` again.
7. Shutdown signals and joins the monitor before notifier, job, library and
   database resources close. Restart needs no replay: the next immediate cycle
   reads whatever remains `grabbed`.
8. Amendment (integration review, 2026-09-26): a completed import is compared,
   under the host write, with each item's currently recorded file, following
   upstream's import-time `UpgradeSpecification` (Sonarr `main`, Radarr
   `develop`). An item is refused when the incoming quality ranks below the
   present one, or at equal quality when its revision (version, then real) or
   its custom-format score is lower; a file equal on every term is accepted,
   as upstream accepts it. A present file the profile no longer grades is no
   bar, as at search time. When every item refuses, nothing is placed and the
   acquisition becomes `failed` with the reason, retaining the transfer data
   (Decision 4); a pack imports for the items it upgrades and names the
   refused count and reason in the `imported` message. The reviewed import
   (ADR-0047) warns in its preview when a live acquisition covers the chosen
   items.

## Consequences

- Completed media reaches the configured library without a manual Import
  action, while torrents may keep seeding from their original hardlinked data.
- The public API, compatibility surfaces, queue states and database schema do
  not change. The interval is fixed in production; tests may inject a shorter
  internal interval.
- A completed transfer containing no supported video is visible as a failed
  acquisition and remains available for explicit inspection and deletion.
- Jellyfin integration remains folder-based. This monitor places the file;
  Jellyfin's existing watcher or scheduled scan discovers it.
