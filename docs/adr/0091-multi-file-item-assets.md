# ADR-0091: multi-file item assets, `incomplete` files and the publication journal

- Status: accepted; implemented for automatic import and for manual import, unit selection included (audiobooks have units of several files; organizing them is not yet supported)
- Amended: 2026-12-28, journal entries of manual imports (section 4, "Manual entries"), and publishing a free name by hard link instead of `os.replace` (section 4, "Publishing")
- Amended: 2026-12-29, an incomplete item is fetched again whole (section 3, "Automatic repair"), which adds `missing_since` (migration `0068`)
- Date: 2026-12-28
- Scope: the file-record model (`item_files` header and `item_file_parts`), what
  an incomplete file means to each consumer, multi-part publication and its
  journal, the `0061` migration guard, and managed versus unmanaged files
- Supersedes: [ADR-0081](0081-item-file-asset-ownership.md), which keeps its
  six requirements for a later split; see "Requirements from ADR-0081" below
- Builds on: [ADR-0016](0016-sqlite-library-record-adapters.md),
  [ADR-0025](0025-compat-resource-id-projection.md),
  [ADR-0038](0038-host-owned-artwork.md),
  [ADR-0052](0052-recoverable-managed-file-organization.md),
  [ADR-0069](0069-subtitle-files-follow-their-video.md),
  [ADR-0070](0070-probed-media-facts.md),
  [ADR-0076](0076-one-transaction-per-host-write.md),
  [ADR-0078](0078-files-deleted-outside-solarr.md),
  [ADR-0079](0079-per-target-change-stamps.md),
  [ADR-0088](0088-background-library-removal.md),
  [ADR-0089](0089-audiobook-media-model-and-first-party-types.md)

## Context

ADR-0081 kept one file per item and refused a `physical_assets` table, because
no scenario it checked needed one. Its accepted boundary was "an item holds one
file". Audiobooks end that boundary: one edition arrives as a single `.m4b` or
as 40 chapter files, and must stay one item (ADR-0089) with all of them
recorded, counted, removed and replaced together. Several items can still share
one file, as a multi-episode video does today.

The relation is therefore many-to-many between an item and a path. It is
still only a name for bytes that Solarr does not own as a separate identity, so
this ADR adds child rows under the existing header instead of a physical-asset
table. The header keeps the row IDs and compat resource IDs that Sonarr and
Radarr clients already hold.

Current code, checked: `ItemFile` (`src/solarr/files.py`) holds one `path`,
`size` and quality for one owner, target and item. `ItemFileStore` writes one
`item_files` row per such key. `FileOrganizationStore.commit_repath`,
`validate_entry` and `paths_at` (`src/solarr/storage/file_organization.py`)
move one header path inside one transaction. `missing_files` forgets a record
only while its root is present and no organization or removal runs for the
title (`_busy`). Import places one file per entry (`_place_and_persist_import`) and then
writes its records and the acquisition's state in one commit, before it unlinks
superseded files.
Migration `0060` is the newest. None of the contracts below exists yet.

## Decision

### 1. Schema: header rows with child parts

`item_files` stays the logical record of one item's file set. It keeps its
row IDs, `compat_resource_ids` and existing columns. The new child table
`item_file_parts` holds the physical names:

| Column | Meaning |
| --- | --- |
| `id` | primary key |
| `item_file_id` | foreign key to `item_files.id`, `ON DELETE CASCADE` |
| `position` | 0-based order; unique per header |
| `path` | the full stored path; unique per header; indexed |
| `role` | `primary` or `supplemental` (see 6) |
| `size` | bytes, `NULL` when unknown |
| `missing` | true when the file is not at `path` at the last scan |
| `missing_since` | when a scan first found it gone (UTC); `NULL` while it is there, and for a part Solarr deleted in a removal that then failed |

- There is **no stored relative path**. A consumer that needs one derives it
  from the root, so a naming change or a move cannot leave it stale.
- A path is unique within one header, not across headers. Two headers may name
  the same path when their items share a file (a multi-episode video).
  Refusing one path for two **titles** is unchanged from ADR-0081.
- The header's `path` is the first primary part by `position`. The header's
  `size` is the sum of all its parts' sizes, or `NULL` when any part's size is
  unknown.
- Probed media facts stay keyed by path in `media_info` (ADR-0070). Parts never
  carry `media_info_json`.
- Within one item, a sibling-collision or superseded check compares every part
  path, not only the header path.

The Python types are `PartRole` (`"primary" | "supplemental"`), `ItemFilePart`
(`path`, `role`, `size`, `position`, `missing`), and on `ItemFile`: `parts`,
`all_paths`, `primary_parts` and `incomplete` (section 3). For an item with no
parts, `all_paths` and `primary_parts` read the header's `path` and `size`, so
single-file records behave as before.

### 2. Compat identity and the inventory hash

- Each header keeps its `compat_resource_ids`, one per header, exactly as
  today. Child parts get no compat IDs.
- An ID that is retired is never reused.
- The `cleanup.py` inventory fingerprint for a one-part item stays
  byte-identical, so existing cleanup review state keeps its hash.
- Sizes are counted once per path, so a file shared by two items adds its size
  once to library summaries and to cleanup.

### 3. `incomplete` semantics

A header is in one of three presence states, read from its primary parts:

| State | Condition |
| --- | --- |
| present | no primary part is `missing` |
| incomplete | some, not all, primary parts are `missing` |
| missing | every primary part is absent |

`missing` is not a resting state. The scan that finds every primary part absent
forgets the record, as it does today for a single file (ADR-0078). A
single-file item is therefore never `incomplete`: its one part is there, or its
record is forgotten. `ItemFile.incomplete` is true when any primary part is
flagged `missing`.

Each consumer's rule:

- **Wanted and RSS.** An `incomplete` item counts as having a file, and no
  Wanted list shows it for being incomplete. The automatic search and RSS sync
  take it up only under "Automatic repair" below. An item whose record was
  forgotten has no file, as today.
- **Monitoring.** An `incomplete` item is never unmonitored: losing chapter 17
  of 40 keeps the other 39 owned and the item monitored. Losing every primary
  part applies the existing unmonitor policy of ADR-0078.
- **Restoration.** A scan recomputes `missing` for every part, even when the
  target's cheap "nothing changed" check would skip it. Putting chapter 17 back
  clears `incomplete` on the next scan.
- **Scanning while busy.** A scan skips a title while an organization,
  removal, or open publication journal (section 4) names it, as it does
  now for organization and removal.
- **API and UI.** Native payloads add an `incomplete` boolean and a `parts`
  list with each part's `missing` flag. The web UI shows the flag from Plan 3
  on, when the first multi-file items exist. Compat payloads gain no new
  fields.
- **Completed-download import.** An incomplete item does not refuse it. `_not_an_upgrade`
  already accepts a file equal on quality, revision and custom-format score
  (ADR-0040), so a complete same-quality replacement restores the missing
  parts. A lower-quality set is still refused.
- **Manual import.** It refuses an item while any recorded part is still on
  disk, whichever part that is, as it refuses an item with a file today.
- **Removal.** Removing an item deletes its present primary and companion
  parts. A missing part reports `already_missing`. If one part cannot be
  deleted, the record keeps ownership of every surviving part.
- **Automatic repair.** Nothing copies in just the missing parts: a complete
  release replaces the whole set, through the usual search, grab and import.
  - *When.* The automatic search and RSS sync look for a monitored item once
    every missing primary part has been gone for a day (`REPAIR_AFTER`), under
    their own settings. Incomplete titles are scanned again on every pass, so a
    part that is back ends it, a part lost since starts the day again, and
    nothing at all is searched for a title whose root folder is away. What a
    failed removal deleted is not lost, and is never due. A drive below the root folder that stays
    away for longer than a day cannot be told from deleted files.
  - *What.* Any release the profile allows that is no worse than what is left,
    in quality, revision and format score. Neither the cutoff nor "upgrades
    allowed" is asked, since the item is not whole. The release that brought
    the present files may always bring them again, even where its name states
    another quality or none ([ADR-0092](0092-audiobook-acquisition.md),
    "Regrading"). A download client that still holds it is handed the same
    release, and one that recognizes it, as torrent clients do, downloads nothing.
  - *What is not.* An item whose module verifies downloads is left out while
    its runtime is unknown: the import could not check a replacement and would
    hold it (ADR-0092, "What counts as a whole book").
  - *Import.* An automatic grab whose files are not what its name said must be
    strictly better than a whole file set, but only no worse than an incomplete one.
    Once the set is whole, no equal release replaces it again.

  A person can still restore the file, and the next scan clears the state.

### 4. Publication journal for multi-part units

**Scope.** The journal is used only when a unit has more than one part, or when
it replaces an existing multi-part asset. A single-file import keeps today's
path, `_place_and_persist_import`, unchanged. Replacing 40 MP3 chapters with
one `.m4b` is a journaled unit; so is replacing one `.m4b` with 40 MP3s.

**Phases.** `staging → publishing → retiring → done`, with two side states:

- `rolled_back`, reachable **only** from `staging`.
- `unresolved`, a review state. It is entered when recovery finds evidence it
  cannot match. Nothing is deleted in that state. The entry is reported for a
  person, and its files stay protected from removal and unused-transfer cleanup
  until resolved. There are three ways out. Reconciliation checks the evidence
  again each time it runs, so moving a foreign file away lets publication
  finish. Removing the acquisition deletes the entry, and so does removing the
  title without its files (see "Other paths").

The journal is a SQLite table written by `storage/import_journal.py`, created
by migration `0062`. Each entry stores: the target, its item keys, the
acquisition ID, the root path, and for every part its source path, staged path, destination
path, role, position and, once staged, the filesystem identity (inode, size) of
the staged file. It also stores each superseded managed part's path and the
identity it had when the unit started. The device number is left out: some
filesystems (btrfs, NFS) give a new one after a restart, which is when recovery
runs, and identity is compared only under recorded names. Identity is only
compared during the operation. Closing an entry deletes its part rows and the
identities with them. It is never an asset's ID (requirement 1 below).

**Staging.** A destination that holds a file the unit does not replace refuses
the import before an entry is made or a byte written, so a download held for it
is not copied again at every poll. The entry, with every planned temporary and
destination name, is committed before the first byte is written. Every part is then written under
its Solarr-owned temporary name in its destination folder, so each publish is a
same-filesystem link or rename. Identities are recorded once all parts are
staged. Before the entry leaves `staging`, under `WriteCoordinator`, each
destination must be absent, a managed part that this unit replaces, or already
the staged file (a file imported onto itself, or a download already linked
there), which counts as in place. A foreign file found here refuses the import, and the entry goes to
`rolled_back`: nothing has been published. This check under the lock is the one
that counts. Recovery from `staging` deletes the
recorded temporary names, half-written ones included, then goes to
`rolled_back`. The names are unique to the entry, so nothing else can be there.

**Publishing: forward only.** Once `publishing` is committed, no rollback is
taken, even after a crash. Replacing a superseded part with `os.replace` can
overwrite a name that another chapter needs (`01.mp3`), so the old bytes are
gone. Recovery completes the
remaining parts from the recorded staged files. Every part is judged before any
is touched, so an unresolved unit is left as it was found. The destination
decides, checked in this order for each part:

1. The destination has the staged file's identity: the part is in place. Unlink
   the staged name if it is still there, which happens when a crash fell between
   linking the file and unlinking its temporary name, or when both names were one
   inode already.
2. The staged file is present with its recorded identity and the destination
   is absent: `os.link` the staged file to it, then unlink the staged name. A
   link cannot overwrite, so a file that took the name since it was judged is
   kept and the entry goes to `unresolved`. A filesystem without hard links
   checks that the name is free and then renames.
3. The staged file is present with its recorded identity and the destination is
   a superseded managed part with its recorded identity: `os.replace` the staged
   file onto it. This is the only overwrite.
4. Anything else, such as a foreign file at the destination or no staged file
   left: `unresolved`. Nothing is replaced or deleted.

This holds for a download's entry and a manual one alike. Closing an entry also
unlinks a temporary name still linked beside its published one.

If the root folder is unavailable (`unavailable_root(root)` reports it unmounted),
recovery waits and changes nothing, in every open phase.

**Retiring: one transaction.** The inventory update (`ItemFileStore.record` for
the item keys), the acquisition's transition to `imported`, and the journal's
move to `retiring` commit in **one SQLite transaction**. No other commit comes
between them. Only after that commit are the superseded managed parts unlinked.
A superseded path is unlinked only if no current record names it and its
identity still matches the one recorded. Any other superseded path is skipped:
a reused `01.mp3` now belongs to the new set. A superseded name that is the same
file as a published one is kept too, since on a mount that aliases names
unlinking it would delete the new file. The entry then moves to `done`
either way. An unlink that fails is noted on the acquisition, as for a
single-file upgrade today, and does not keep the entry open. If a published
destination is missing at that moment, as with one mount of the title's folder
away, a superseded path found absent is not known to be gone: the entry still
closes, the acquisition notes that the replaced files could not be checked and
may still be there, and their paths are logged. Recovery in
`retiring` does only this unlinking.

**Open and closed.** `done` and `rolled_back` close an entry; its row stays as
the record of the outcome, except that a download keeps one `rolled_back` entry:
beginning again replaces it. An entry in any other phase, `unresolved` included,
is open. While an entry is open, no other import starts for its items.

**When reconciliation runs.** At startup, in `api.py`, before
`acquisition_monitor.start()`. An import attempt also reconciles its
acquisition's open entry first, so an error that did not stop the process, or a
root folder that was away at startup, is retried without a restart.

**What the guarantee covers.** The journal makes Solarr's records and its
recovery consistent with the disk. The inventory describes the old set until
the `retiring` commit, and the new set only after every new part is in place.
It never records a mixed set, unless a person drops an `unresolved` entry: the
old records then stay, since they still own every path, over whatever had
already been published. A media server (Audiobookshelf, Jellyfin) that
scans during `publishing` can see a mixed folder. Solarr cannot prevent that,
because the filesystem is not atomic across files. The journal bounds how long
the mix lasts, and it does not hide it.

**Manual entries.** An import a person starts has no acquisition. Its entry
keeps in `inventory_json` (migration `0064`) what the records will say, frozen
before publishing: quality, revision, release title and format score. The items
and files are the entry's own. In the acquisition column it holds a key of its
own, `manual:<uuid>`, which also names the lock that lets one caller at a time
work on it, as the transfer's lock does for a download. The retiring commit
records the files from the inventory and changes no acquisition; what would be
noted on one is logged and returned to the caller.

- Startup finishes or undoes it, the monitor finishes a `retiring` one, and
  repeating the manual import reconciles it first.
- An `unresolved` one has no queue entry to remove. Its message says what is in
  the way and to repeat the manual import; removing the title without its files
  drops it.
- An inventory that cannot be read makes the entry `unresolved` before any file
  moves, and only removing the title without its files ends it.
- Only the latest `rolled_back` attempt for the same items is kept.
- The downgrade of `0064` refuses while a manual entry is open.

**Other paths.** While an entry is open:

- `acquisition_removal.py` and `unused_transfers.py` treat its source and
  staged paths as protected: they neither delete nor flag them.
- Organize refuses the title, library removal refuses to delete its files or
  one item's file, and the missing-file scan skips it. A refusal says why the
  import is unfinished and, for `unresolved`, that removing the queue entry
  gives up on it. This covers a single `.m4b` that 40 files are replacing,
  which Organize would otherwise rename.
- Removing the title **without** its files is allowed in every open phase, so a
  root folder that is gone for good does not block a title forever. It touches
  no file and drops the entry in the transaction that removes the title, after
  which the acquisition is removed as usual. It holds the transfer's lock, and
  is refused while the import is running. Only the running host holds those
  locks, so the offline CLI refuses.
- Automatic stalled-download handling leaves a download with an open entry
  alone: giving up on an import is a person's decision.
- Removing the acquisition reconciles the entry first, which rolls `staging`
  back. An entry still in `staging`, `publishing` or `retiring` afterwards, as
  while the root folder is away, refuses the removal. One that is `unresolved` is
  deleted, every file is left where it is, and the transfer's data is kept even
  when its deletion was asked for. The records stay as they were. The answer
  says, where it applies, that the client was not told so as to keep the data
  (`detached`), and that the title may now hold files of two releases or
  temporary files in its folder (`left_behind`); the paths are logged.
- Recovery that finds the target gone goes to `unresolved`. It never records
  files for a title that no longer exists.

### 5. Migration `0061` guard (ADR-0081 invariant 5, read exactly)

`0061` checks before its first DDL statement, because SQLite DDL is not rolled
back. It refuses to start only when an organization operation is `queued` or
`running`. The refusal names the recovery: "start the previous version once to
finish or reconcile organization." That start reconciles exactly those two
states, so it always clears the refusal.

`partial` and `interrupted` operations do not block, whatever phase their
entries are in. A move that fails keeps its entry in `publishing`, and startup
never revisits a resting operation, so blocking on the phase would refuse the
upgrade with no way out. Their retry (`partial`/`interrupted → queued`) works
after the upgrade, because `validate_entry` and `commit_repath` keep header and
part in step and the frozen record snapshots keep their keys.

`0061`, `0062` and `0064` can be interrupted (a full disk, a killed container) and run
again. SQLite commits a DDL statement on its own, so the version can stay behind
while a table or column already exists. At that version it can only be a
leftover: each migration drops its own tables before creating them, and `0062`
and `0064` add their column only when it is absent.

The downgrade of `0061` refuses if any header has more than one part, because a
second path cannot be kept in one column. Otherwise it drops the triggers and
the table.

### 6. Managed and unmanaged files

- **Managed part.** A path recorded in `item_file_parts`. Import places it,
  upgrade retires superseded ones, and removal or organization moves or unlinks
  it. Each of these acts only on recorded paths, and only after its own checks
  of the file at that moment (ADR-0081, Consequences).
- **Managed companion.** A part with role `supplemental`. It is recorded, moves
  and is removed with its item, carries no quality and does not count toward
  `incomplete`. Plan 2 writes primary parts only. The role exists so a later
  plan can record a companion without a schema change.
- **Unmanaged sidecar.** Any file not recorded, such as `cover.jpg` or an
  Audiobookshelf `metadata.json`. Import, upgrade, removal and organization never
  record, move, replace or unlink it. No whole directory is swapped. Subtitles
  keep the rules in ADR-0069 and ADR-0070, where they are read from disk.

### 7. Scope for now

- **Organize.** A preview of a multi-part item is blocked, with the explicit
  reason that grouped organization of several files is not yet supported. The
  blocking reason stays until grouped organization lands.
- **Manual import.** A scan lists a unit of several files as one entry with its
  parts, and preview and import take its `paths`. The host checks the parts in
  `manual_import.py` and accepts any list of them, so the web UI can take apart
  a unit the host is unsure of and match loose files together.

## Requirements from ADR-0081

ADR-0081 listed six requirements for any later split. Each one holds here:

1. **No device or inode as identity.** Parts are identified by header and
   position. Inodes appear only in the journal, compared during one
   operation and deleted when its entry closes. They are not an asset's ID.
2. **Compat IDs kept, retired ones never reused.** Headers keep their IDs, and
   migration `0061` backfills one part per existing header without touching
   `compat_resource_ids` (section 2).
3. **`target_revisions` and `catalog_generation` triggers.** Counter 3
   (`host_fact_generation_item_file_parts_*`) and counter 6
   (`target_revision_item_file_parts_*`, joined to `item_files`) are created on
   `item_file_parts` for insert, update and delete, after the backfill, so that
   existing targets are not stamped during migration (ADR-0079).
4. **Probed facts migrate without loss; subtitles stay on disk.** `media_info`
   stays keyed by path and is not copied to parts. `MediaFacts` gains a defaulted
   `tags` field and `MEDIA_INFO_REVISION` is not bumped. Subtitles are read from
   disk (ADR-0069, ADR-0070).
5. **Start only with no unfinished organization.** Section 5 gives the exact
   reading: `queued` and `running` operations block; resting `interrupted` and
   `partial` operations do not, and stay retryable.
6. **Qualified on a copy of real data.** Before merge, `0061` runs on a copied,
   populated database (a snapshot fetched as `docs/development.md` describes).
   The qualification also uses seeded multi-episode and pre-`0061`
   `partial`/`interrupted` organization fixtures. The check confirms that every
   file reference and compat ID survives, and that refusal, deletion and
   interrupted recovery still work.

## Alternatives considered

- **A `physical_assets` table.** It would give one ID per file. A multi-part
  item still needs an item-to-path relation, so the table adds an identity that
  must be kept in step with compat IDs, and it rewrites import, removal,
  organization and the compat projection together. Child rows under the header
  meet the need with less change.
- **One item per chapter.** It breaks monitoring, search and compat IDs for one
  edition, and it makes a 40-chapter book 40 wanted items.
- **Storing a relative path on each part.** It goes stale when naming or
  organization moves the item. Deriving it from the root avoids that.
- **Rolling back after `publishing` starts.** Replacing a superseded part
  overwrites the old bytes, so a rollback would need copies that the design does not keep.
- **Swapping the item's whole directory.** It would remove `cover.jpg` and
  `metadata.json`, which are not Solarr's to delete.

## Consequences

- Every path consumer enumerates all parts of an item: acquisition removal,
  unused transfers, missing files, file organization, manual import, library
  summaries, cleanup and media analysis pruning.
- Multi-part organization is blocked until grouped organization lands. Users
  see the reason, not a partial move.
- The inventory describes an unfinished multi-part publication only through the
  journal, so startup reconciliation must run before monitors start.
- The journal is the only new durable state for imports. Its `unresolved`
  entries are the only ones that need a person.

## What would reopen this

- A client that needs one shared file ID for several parts of one item.
- Deliberate ownership of one file by two titles.
- Deleting a managed part without a person reviewing it.
- A media server that must never observe a mixed folder, which would need a
  different publication strategy than the journal provides.
