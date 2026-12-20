# ADR-0078: Files deleted outside Solarr

Status: accepted (2026-11-28).
Problem: no setting to unmonitor deleted items.
Builds on: ADR-0056 (catalog refresh), ADR-0050 (managed files),
ADR-0052 (file organization), ADR-0015 (media claims).

## Problem

Solarr never noticed a library file that someone deleted outside it. The
record stayed, so the item read as having a file: it was not listed as
missing and was never searched for again, and its stored quality kept
bounding upgrades. Upstream notices on every rescan, and with *Unmonitor
Deleted Episodes* (Sonarr) or *Unmonitor Deleted Movies* (Radarr) also stops
monitoring the item, so a deliberately deleted episode or movie is not
downloaded again.

## Decision

1. **A refresh looks for each recorded file on disk.** Upstream rescans after
   `RefreshSeries` and `RefreshMovie`, including a series whose refresh it
   skips (`RescanAfterRefresh` defaults to *Always*). Solarr's catalog
   refresh does the same for every title its pass looks at: refreshed, failed
   or not due. Titles a pass's budget defers wait with their refresh. A manual
   refresh of one title also scans it.
2. **Only a path the disk says is not there is forgotten.** Upstream lists
   the series folder and drops every record not in the list
   (`MediaFileTableCleanupService`, reason `MissingFromDisk`). Solarr checks
   each recorded path itself (`lstat`). A missing file or a parent that is no
   longer a directory counts as gone; any other error, such as no permission,
   keeps the record. So a record outside the title's folder is checked where
   it is, not dropped for being elsewhere. A file whose real location is
   outside its root folder (a symlinked title folder, a path set elsewhere)
   counts as gone only while its own folder exists, since an unmounted share
   takes that folder with it. A folder deleted there by hand therefore keeps
   its records, a deliberate difference from upstream.
3. **An unmounted drive changes nothing.** As upstream's `DiskScanService`,
   a title whose root folder is missing or empty is not looked at. A pass
   logs one warning naming the titles it skipped, as it does for refused
   refreshes. A title with no root folder, or one whose files are being
   organized (ADR-0052), is not looked at either. These are read only for a
   title with a file missing, so a title whose files are all there costs one
   query and its `lstat` calls.
4. **The record is re-read under the host write.** The scan finds missing
   paths outside the lock, then takes it, checks the root folder again (the
   wait can be long while an import copies) and reads each record again. A
   record an import or upgrade replaced meanwhile, or whose file came back,
   is kept. The media module is resolved before the lock. A forgotten record publishes `ItemFileChanged`, so
   open pages refetch.
5. ***Unmonitor deleted items*, off by default.** Upstream's default is off
   in both apps. With it on, the items whose records were forgotten stop
   being monitored, in the same write. What that means differs by media type
   upstream, so the media module answers it (`LostFileModule`):
   - TV: each episode is unmonitored, as Sonarr. Sonarr defers that until
     the scan ends; the result is the same.
   - Movies: Radarr unmonitors the movie. A lost default edition, or a
     movie's only edition, unmonitors the movie target; an independently managed edition (ADR-0015) is its
     own item, so only that edition is unmonitored.

   A module without the hook unmonitors the items themselves.
6. **A native setting, no compat route.** `GET`/`PUT
   /api/v1/settings/unmonitor-deleted` (`{"enabled": bool}`), `solarr
   settings unmonitor-deleted` and `set-unmonitor-deleted --enabled`, and a
   *Deleted files* panel on Media management, where upstream keeps the
   setting under File Management. Solarr serves no
   `/api/v3/config/mediamanagement`, so upstream's
   `autoUnmonitorPreviouslyDownloaded*` fields have no compat home yet.

## Consequences

- A file deleted by hand, or by a media server, reads as missing after the
  next refresh. With the setting off, automatic acquisition grabs it again,
  as upstream.
- Each pass stats every recorded file of the titles it looks at, about
  50,000 calls for 1,000 series. That is cheap on local disks; on a slow
  network mount it lengthens the hourly pass.
- A drive that is mounted but has lost some of its files is
  indistinguishable from deliberate deletion, as upstream.

## Rejected

- **Unmonitor without forgetting the record.** Smaller, but the item would
  keep reading as having a file, which is the gap this closes, and it is not
  upstream behavior.
- **Listing each title folder, as upstream does.** It drops records outside
  the folder and needs a directory walk per title. Checking the recorded
  paths answers the same question with less IO.
