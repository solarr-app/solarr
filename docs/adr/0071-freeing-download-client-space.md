# ADR-0071: Freeing download-client space after import

Status: accepted (2026-11-05).
Builds on: ADR-0018 (plugin contract), ADR-0021 (one shared downloads mount),
ADR-0035 (`deleted_data`, `detached`), ADR-0040 (completed-download monitor),
ADR-0044 (transfer identity), ADR-0045 (opt-in library deletion), ADR-0046
(blocklist), ADR-0064 (stalled downloads, the opt-in setting pattern).
Amends ADR-0046 Decision 6 for imported entries.

## Problem

Once an acquisition is imported, Solarr never speaks to its download client
again. Nothing polls it, and removing or blocking it with *delete data* skips
the client, while the answer still reads as a plain removal. On 2026-10-18
about 180 GB of seeding data on the maintainer's deployment was linked by no library file, most of
it releases Solarr had replaced (R05: blocking an imported release leaves its torrent seeding).

Import hardlinks a transfer's files into the library, or copies them across
filesystems (`_place`). Removing a hardlinked transfer whose release is still
the item's file frees nothing, because the library keeps the inode. Space comes
back for releases an upgrade replaced or a block rejected, and for copies.

## Upstream behavior (verified 2026-11-05)

Radarr and Sonarr `develop`:

- **Remove Completed** (`RemoveCompletedDownloads`, per download client, off by
  default) is the only automatic removal. `DownloadProcessingService` publishes
  `DownloadCanBeRemovedEvent` each monitoring pass for tracked downloads that
  are `Imported` and `CanBeRemoved`. `DownloadEventHub` then calls
  `RemoveItem(item, deleteData: true)`. Every call site deletes data.
- **qBittorrent's `CanBeRemoved`** (`QBittorrent.cs`) requires
  `RemoveCompletedDownloads`, a state of `pausedUP` or `stoppedUP`, and
  `HasReachedSeedLimit`. That last check is met by any one of the ratio limit,
  the seeding-time limit or the inactive-seeding-time limit, each per torrent
  or the global preference when the torrent's value is -2. A value of -1 means
  no limit. Indexer seed criteria are pushed to qBittorrent as per-torrent
  limits when the torrent is added.
- **No other path touches an imported torrent.** Imported downloads leave the
  queue, so `DELETE /queue/{id}` cannot reach them. An upgrade
  (`UpgradeMediaFileService`) recycles the old file and leaves its torrent
  alone. *Mark as failed* from History passes no tracked download, so the
  client is not called.
- **There is no list of unused transfers.** Upstream users rely on third-party
  tools for that, such as qbit_manage.

## Decision

1. **Contract signal.** `DownloadStatus` gains `seed_goal_met: bool | None = None`.
   It means the client is finished with a completed transfer: a torrent has
   stopped at its share limit, or a Usenet job has completed. `None` means the
   client cannot tell, and the host then never removes the transfer
   automatically. This is a defaulted field, so the contract version stays 1,
   as with ADR-0064's `stalled`.
   - The qBittorrent adapter reports upstream's `CanBeRemoved` test: a state of
     `pausedUP` or `stoppedUP`, plus a reached ratio, seeding-time or
     inactive-seeding-time limit. Each limit is per torrent, or the global
     preference when the torrent's value is -2. The goal is therefore the
     client's own limits; Solarr holds no seed numbers. A ratio counts as
     reached within 0.001 of the torrent's own limit, or rounded to two places
     against the global one, as upstream compares them.
   - SABnzbd reports `True` for a completed job. SABnzbd's `del_files` leaves a
     completed job's output, so its removal deletes that output itself, as
     upstream's `DeleteItemData` does, and only the job's own: a folder named
     after the job (or the one holding its reported file), or else the single
     file. A folder not named after the job is one SABnzbd's sorting shares, so
     it is left; upstream instead refuses a category with sorting on. A path the
     host cannot place is refused before SABnzbd forgets the job, and a failed
     delete afterwards is logged, as upstream does.
2. **Contract listing.** A new optional capability,
   `DownloadClientListing.transfers() -> tuple[DownloadStatus, ...]`, returns
   every transfer in the adapter's own category, as the adapter is configured.
   The host never learns the category name: it stays plugin configuration.
   - An adapter answers `None` when nothing scopes its transfers, such as no
     category configured. The host may remove what a listing returns, so it must
     never be handed another application's transfers.
   - A listing may leave `files` empty to stay one request. The host asks
     `status` for the files of a transfer it acts on, as today: absolute paths
     in the shared downloads mount (ADR-0021), and for SABnzbd the files of the
     job's storage folder, which the adapter enumerates.
   - A client without the capability, or with no category, has no
     unused-transfer list and no automatic removal; explicit removal still
     works.
3. **Explicit removal of an imported entry.** Native *remove* or *block with
   remove* plus `delete_data` on an imported acquisition now removes its
   transfer and data at once, because a person asked. This amends ADR-0046
   Decision 6, under which only a transfer still downloading was cancelled.
   - Without `delete_data`, an imported transfer is left seeding, as today.
   - The Downloads and block dialogs read the transfer's status first and warn
     when its seed goal is not met or is unknown, since a private tracker may
     count that as hit-and-run.
   - The answer reports what happened: `deleted_data`, and `detached` with the
     client's refusal.
   - *Amended 2026-12-02:* a failed entry's transfer is reached the
     same way. Before, the choice was offered and did nothing. Its transfer may
     have failed in the client and list no files, so the *Finished* guard does
     not apply to it: it is removed unless one of its files is a library file.
     Where the client gives no paths, its file names decide, and where it gives
     no names either, any library file for the same items keeps it: a person may
     have imported it by hand, which no entry's id records. A client that no
     longer has the transfer is reported as that, never as data deleted.
   - The compatibility queue keeps today's answer for an imported id and never
     calls the client. Upstream cannot reach an imported download through its
     queue, so it has no behaviour to mirror there.
4. **Two guards before any data is deleted.** These apply to explicit,
   automatic and unused-transfer removal alike.
   - **No library file at a client path.** Removal is refused when any of the
     transfer's reported files is a recorded library file: the same path, or
     a path that differs only in case and is the same entry on a mount that
     does not tell them apart (`_same_entry`). A hardlink under another name is
     safe to remove; deleting the library's own name is not.
   - **Finished.** Removal is refused unless the client reports the transfer
     completed, since only then are its files known.
   - **Shared handles.** One handle can belong to several acquisitions, because
     a regrab of the same release re-adds the same torrent (ADR-0044). Removal
     is refused while another acquisition sharing that (client, handle) is
     still grabbed.
   - A removed transfer is unbound from every acquisition that shared it, and a
     history line says it was removed. Only the handle changes: the entries are
     read again after the client calls, so nothing written meanwhile is lost.
5. **Automatic removal, opt-in.** A host setting,
   `completed_downloads.remove` (default off), is exposed at
   `GET/PUT /api/v1/settings/completed-downloads` and in a *Completed
   downloads* panel beside *Stalled downloads*. This is upstream's Remove
   Completed as one host setting rather than one per client, matching the
   stalled-downloads setting.
   - When the setting is on, the download monitor lists each capable client's
     transfers once per pass and matches them to imported acquisitions by
     (client, handle).
   - It removes each transfer with its data once `seed_goal_met` is `True`, and
     only if the Decision 4 guards hold.
   - It runs under the transfer's lifecycle lock after re-reading the entries.
   - A client that cannot be listed is skipped, with one warning per episode.
6. **Unused-transfer list.** `GET /api/v1/download-transfers/unused` lists,
   per capable client, the completed transfers that no recorded library file
   links.
   - "Links" means a transfer file and a library file share the same
     `(st_dev, st_ino)`, or are the same path.
   - Transfers bound to a grabbed acquisition are excluded, since they may
     still import.
   - A transfer whose files the host cannot see (no files reported, or a file
     it cannot stat, as when the client's save path is mounted elsewhere) is
     unknown, not unused. It is left out, and the client's row says how many.
     Otherwise every hardlinked transfer would look unused. A link without a
     target is passed over and the other files decide, unless a library file that
     is not there either leads to the same place: then the transfer is in use.
   - Each row carries the client, handle, name, size, ratio, `seed_goal_met`
     and the acquisition it came from, if one is known.
   - `POST /api/v1/download-transfers/remove` removes the selected transfers
     with their data, and reports an outcome for each. It re-checks each one
     first: the client must list it as its own (so a caller can never name
     another application's download), its files must be visible and unlinked,
     and the Decision 4 guards must hold.
   - The view is an *Unused downloads* tab under Activity. `solarr` commands
     cover both routes.
   - A copied import shows as unused: the library holds its own copy, so the
     transfer's data is duplicate space.

## Alternatives considered

- **Solarr-held ratio and time settings.** These would disagree with the
  client's own limits. They are also more to configure for the same outcome
  upstream already gets from the client.
- **Indexer seed criteria pushed on add.** This is upstream's other half, and
  compat accepts `seedCriteria` today but ignores it. Left for later: removal
  reads whatever limit the torrent holds, so adding it later changes when a
  goal is met, not how removal works.
- **Removing only replaced or blocked releases automatically.** This would
  leave a hardlinked release seeding forever after its goal is met, which
  differs from upstream's Remove Completed for no space benefit.
- **Waiting for the seed goal on explicit removal.** That needs a
  pending-removal record that survives restarts. Refusing until seeded makes a
  person come back later. A warning before the action leaves the choice with
  the person who asked.
- **Matching on `st_nlink > 1`.** A hardlink from outside the library would
  also count, so a transfer would look used when it is not.

## Consequences

- With *delete data*, a replaced or rejected release can be cleared from
  Downloads or the block dialog. Its space comes back unless another library
  file still links it.
- With the setting on, every imported torrent leaves the client once qBittorrent
  stops it at its limit. A torrent qBittorrent never stops, because its limit
  is -1 or its action is not to pause, stays put, as upstream.
- Unused transfers can be found and removed without opening the client. Usenet
  folders count too.
- A removal reads the client's file list and stats each file, and the unused
  list stats every recorded library file per request. That is bounded by
  library size and runs only on demand. The list reads each finished transfer's
  files with a few calls in flight at once, so a large category is slower to
  list than to remove from.
- A regrab that re-adds a finished torrent is bound to its entry only after the
  client answers. A removal of that same transfer in between is not stopped by
  the shared-handle guard. The regrab is then bound to a transfer the client
  no longer has, and is handled as any download a client lost. This
  window is short and needs a regrab of an already finished release, so it is
  recorded rather than locked against.
- Third-party clients gain these features by setting `seed_goal_met` and
  implementing `transfers()`. Without those, they keep today's behaviour,
  except that explicit removal now reaches imported entries.
