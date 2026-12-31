# State machines

Every lifecycle Solarr keeps, explicit (an enum or state column) or implicit
(flag combinations, row presence, in-memory maps): its states and how each is
stored, the invariants code relies on, the transitions that move it, and the
invalid states the code can actually reach. Updated 2026-11-07 from a
read-through of every machine below; artwork and the web
client's lifecycles added 2026-11-28; the multi-part publication journal and
the `incomplete` file state added 2026-12-28 (ADR-0091).

**Keep it current.** A change that adds a state, a transition or a lock to one
of these machines updates its section in the same commit. A newly found
reachable invalid state goes into its machine's *Reachable invalid states*
table with evidence and a link to its issue. A fixed row stays, so the
evidence stays findable.

Each invalid-state row says how it was confirmed: **test** (a regression test
reproduces it on the old code), **read** (the path is confirmed by reading but
needs a fault or timing to trigger), or **speculative** (the trigger itself is
unproven).

## Concurrency model all machines share

| Mechanism | Where | What it serializes |
| --- | --- | --- |
| `WriteCoordinator` | `host/writes.py` | One process-wide `RLock` around most application writes (`writes.run`). Search-operation store writes do **not** take it; they rely on SQLite. |
| Per-transfer `RLock` | `acquisition.py` `_TransferLifecycle` | Import, removal, fail-and-block, release of one `(client, handle)`. Keyed `("acquisition", id)` for an entry with no handle. Never evicted. |
| SQLite | `storage/database.py` | WAL, `busy_timeout = 5000`. A write past 5 s raises `OperationalError` instead of waiting. |
| pysqlite transactions | everywhere | No `BEGIN` before the first DML, so **two SELECTs in one `session.begin()` can see different commits**. A read-then-guarded-write is safe only if the write re-checks in its `WHERE`. |
| Store calls | every `storage/*` method | Each opens its own transaction. A transition spanning several store calls is **not atomic**. |

**Lock order:** transfer lock, then write lock (`import_completed`,
`remove_finished_transfer`, `stalled_downloads`, the block flow). Nothing takes
them the other way round.

---

## 1. Job

`jobs.py` `JobService`, `storage/jobs.py` `JobStore`, table `jobs`.

**States.** `queued → running → completed | failed | cancelled` (`JobState`;
the last three are `TERMINAL_JOB_STATES`).

**Invariants.**

- J1. A terminal job never changes state. Every writer is guarded:
  `compare_and_set`, `end_job` (only from an unfinished state), and
  `_interrupt_stale` (startup only, under the database lease).
- J2. `created ≤ started ≤ ended`. `Job.__post_init__` refuses anything else.
  Every writer clamps: `end_job` stores `max(started, ended)`,
  `JobService` clamps its start and end, `_interrupt_stale` ends at
  `max(now, started or created)`, and a stored inverted row loads clamped.
- J3. The `search` and `generic` lanes each close one way only at shutdown.

| From | Trigger | Guard | To | Boundary |
| --- | --- | --- | --- | --- |
| — | `submit`, or a domain store inserting the row (`reserve`, `accept`, cleanup `create`) | lane open | queued | one transaction |
| queued | `JobService._run`, retried until written | CAS `state = queued` | running | write lock |
| running | operation returns or raises (`_finish`), retried until written | CAS `state = running` | completed / failed | write lock |
| queued / running | domain store `end_job` (search finish/fail/cancel/expire/recover, cleanup) | unfinished | completed / failed / cancelled | inside the domain transaction |
| queued / running | `JobService.__init__` (`_interrupt_stale`) | startup | failed "interrupted by host restart" | one transaction |

**Reachable invalid states.**

| State reached | How | Impact | Confirmed | Status |
| --- | --- | --- | --- | --- |
| `ended < started` stored; every later load raises, including the job listing `JobService.__init__` runs at start | `expire(now)` took `now` before its write waited for the lock, and a worker's queued→running CAS committed in between. A clock stepping back did the same to every writer, including `_interrupt_stale` at a boot whose clock is behind the last run's (found by review). | host cannot start | test | fixed |
| generic job stays `queued` or `running`, no log line | its start or terminal write raises (database locked or full); the executor dropped the exception | clients polling it never get an answer, until restart | test | fixed: logged, and retried until the write lands (`JobService.persist`); only a host stopped while it still fails leaves it to the next start. |

---

## 2. Search operation and reservation

`search_operations.py` `SearchOperationCoordinator`,
`storage/search_operations.py`, tables `search_operations`,
`search_reservations`; ADR-0044, ADR-0051.

**States.** `phase` (`SearchPhase`, transitions in `PHASE_TRANSITIONS`):
`queued → searching → dispatching → (finishing) → finished`, ending in
`cancelled`, `failed`, `uncertain`, `timed_out` or `interrupted`. Beside the
phase are `generation` (the fencing token), `cancel_requested`, `outcome`,
`deadline`, `late_acquisition_id`, and the linked job's state. A row in
`search_reservations` per `(owner, target, item)` means the item is busy. RSS
operations are also tracked in memory (`_supplied`).

**Invariants.**

- S1. A phase moves only along `PHASE_TRANSITIONS`; each guarded `UPDATE` takes
  its source phases from the table.
- S2. Reservations exist ⇔ the phase is active.
- S7. `begin_running`, `finish` and `fail` are retried until written, the deadline
  ends the search (the generation then fences them) or the host stops.
  A failed watchdog pass is retried too.
- S3. Phase terminal ⇒ job terminal. The converse can fail: see the failed-job row
  below.
- S4. One active operation per item (the reservation primary key). An exact
  repeat joins the active operation; a partial overlap is `SearchBusyError`.
- S5. At most one dispatch per generation (`begin_dispatch` guard). Cancel and
  timeout bump the generation, fencing the old worker.
- S6. Past `dispatching` the outcome is either known or `uncertain`, never
  "nothing happened".

| From | Trigger | Guard | To | Side effects |
| --- | --- | --- | --- | --- |
| — | `reserve` | no live blocking reservation (stale ones are reclaimed) | queued, gen 1; job queued | job row, operation and reservations in one transaction; retried up to 3× on `IntegrityError` |
| queued | `begin_running` | gen, phase, job running | searching | deadline reset |
| searching | `begin_dispatch` (`authorize_dispatch`) | gen, not cancelled | dispatching | then the client `add`, outside any lock |
| searching / dispatching / finishing | `finish` | gen, phase | finished; job completed | reservations deleted, one transaction |
| queued / searching | `cancel` | gen, phase | cancelled, gen+1; job cancelled | reservations deleted |
| dispatching | `cancel` | gen, phase | finishing (job stays running) | outcome later becomes `download_already_started` |
| any active | `fail` (the run raised) | gen, phase | failed, or uncertain if dispatched and `DispatchStatusUnknown`; job failed | reservations deleted |
| any active | `expire` (watchdog) | deadline passed, phase (not the job state) | timed_out, or uncertain if dispatched | reservations deleted |
| any active | `recover` (startup) | phase | interrupted, or uncertain if dispatched | reservations deleted |
| any active, job terminal | `reserve` reclaims it | gen, phase | failed, or uncertain if dispatched | reservations deleted |
| — | `finish` after the deadline won | phase already terminal | unchanged; `late_acquisition_id` set | the late acquisition is kept as evidence |

**Reachable invalid states.**

| State reached | How | Impact | Confirmed | Status |
| --- | --- | --- | --- | --- |
| job failed, phase `dispatching` (or `queued`/`searching`), reservations held | `finish`/`fail`/`begin_running` raises (lock timeout: these writes skip the coordinator, so a long application write can outlast `busy_timeout`); `JobService` then ends the job. `expire` filtered on unfinished jobs and `reserve` joined the dead operation. An earlier fix covered `recover`, which alone left the item stuck until a restart. | the items can never be searched until restart; a manual search returns the old failure | test | fixed |
| a new request joins an operation that just finished | `reserve`'s blocking SELECT and its `_load` straddle a `finish` commit (no snapshot without DML) | the caller gets the previous outcome instead of a new attempt | read | fixed by the same reclaim |
| a stale operation reclaimed by `reserve` comes back | the same request also overlaps a live operation, so `SearchBusyError` rolls the reclaim back | none: the next call or `expire` reclaims it | read | accepted |
| an operation's outcome reads `timeout` while its job keeps an earlier failure message | `expire` times out an operation whose job had already ended (the first row's case) | cosmetic disagreement | read | accepted |
| reservation freed while a dispatched add is still being committed | `_commit_reusing` waits up to 30 s for its lock; `expire` makes the operation uncertain and frees the items; a second search can add again | a possible duplicate add | read | accepted by ADR-0044 ("repeated add calls after an uncertain result") |
| an RSS operation id is left in `_supplied` | cancelled or expired while still queued, so `_execute`'s `finally` never runs | memory only | read | accepted |
| a sweep item backed off though it was never searched | the search lane closes at shutdown, `schedule_stored` raises, the sweep's generic `except` counts a failure | one extra back-off step | read | accepted (shutdown only) |

---

## 3. Acquisition

`acquisition.py`, `queue.py` `AcquisitionState`, `storage/acquisitions.py`,
tables `acquisitions`, `active_transfers`, `acquisition_history`; ADR-0021,
ADR-0044, ADR-0071.

**States.**

| State | Stored as |
| --- | --- |
| failed: no release (the search chose nothing) | `state = failed`, `release IS NULL`, `search_failure` |
| failed: release not fetched (the download link of every release tried failed; `release` is the best) | `state = failed`, `release` set, `search_failure = release_not_fetched` |
| failed: client or import refused | `state = failed`, `release` set, `search_failure IS NULL` |
| grabbed, bound | `state = grabbed`, `handle` set, an `active_transfers` row (PK client+handle) |
| grabbed, legacy unbound | the same without the binding row; adopted by `resolve_or_add` |
| grabbed, partially imported | grabbed, `import_failures` set (the files not placed), some `item_files.acquisition_id` already point at it, or none when nothing could be read or placed; the compat queue answers `importBlocked` |
| import in progress | not stored: the transfer lock plus the write lock are held |
| imported, bound / unbound | `state = imported`, `handle` set, or `NULL` after `unbind` |
| superseded alias | `superseded_by` set; left out of `live()` and lists |
| removed | row deleted; `acquisition_history` survives with no foreign key |

**Invariants.**

- A1. Grabbed ⇒ `handle` set.
- A2. An `active_transfers` row exists only for a grabbed entry: at most one
  grabbed owner per `(client, handle)`.
- A3. Terminal states (imported, failed) never revert. `store.update` enforces
  it from one table (`ACQUISITION_TRANSITIONS`): grabbed may settle or
  stay grabbed, a settled entry is only rewritten in place. A retry is a new
  acquisition.
- A4. A grabbed entry is removed or blocked as read under its transfer lock; a block
  refuses (`ENTRY_CHANGED`) if it no longer sits on the
  transfer whose lock it took, which nothing does today. An imported or failed
  entry needs no lock, being terminal.
- A5. The compatibility queue addresses grabbed entries only: upstream's queue
  never lists an imported or failed download.
- A6. Every state change appends history. **Violated** by `store.remove`, which
  appends nothing.
- A7. While an acquisition has an open journal entry (section 5a), the store
  refuses to remove it or to move it out of grabbed, other than by the entry's
  own commit (`ImportUnfinishedError`), and keeps it from being superseded.

| From → to | Trigger | Side effects | Boundary |
| --- | --- | --- | --- |
| ∅ → grabbed, or adopt an existing transfer | `run_automatic` / `grab` → `_transfer` → `_commit_reusing` | client `add`, then insert acquisition, items, rejections, history, binding | `add` has no lock; the insert is one transaction under the transfer and write locks |
| ∅ → failed | nothing chosen, client refused (`ActivationError`) | row plus history | one transaction |
| ∅ → (none) | add timed out or interrupted (`DispatchStatusUnknown`) | the operation ends uncertain; no record | — |
| grabbed → grabbed (message) | `_import_completed` sees the transfer unfinished | history row | transfer + write lock |
| grabbed → failed | client reports failed; `ValueError` on import, except videos the host cannot see, which stay grabbed with `OSError` | — | transfer + write lock |
| grabbed → failed + blocked | `_fail_and_block` (no video, sample…) | block write, then update | write lock, **two transactions** |
| grabbed → imported / partial | `_place_and_persist_import` | link or copy, `os.replace`; N × `_record_files`; `store.update`; unlink superseded files; subtitles; maybe a second update; events afterwards | transfer + write lock, **N+2 transactions plus filesystem effects** |
| any → removed | `remove` → `_remove` | client remove (or `_release_transfer` for imported), then `store.remove` | transfer lock (`queued_only` re-checks the state under it) |
| block flow | `BlocklistService._block_one` | read, block, remove under the transfer lock; then search unless the transfer may be live | transfer lock for block and removal |
| imported → unbound | `_release_transfer` | client delete with data; `unbind` for each sharing record | transfer lock |
| grabbed → imported, unit of several files or replacing one | `_publish_unit`: journal `begin` → `stage` → `publish` → `retire` | the records, the acquisition state and the journal phase commit together; superseded files unlinked after, see section 5a; `ImportCompleted` once, after that commit | transfer lock throughout; **one transaction** for the records |
| grabbed → grabbed (held) | an open journal entry that cannot be finished, or one holding these items | `import_failures` says why; the client's status does not move it | transfer lock |

**Reachable invalid states.**

| State reached | How | Impact | Confirmed | Status |
| --- | --- | --- | --- | --- |
| an imported release blocked, its record dropped, a new search started | compat `DELETE /queue/{id}?blocklist=true` resolved any acquisition id and acted on a record read before the lock; a cleanup tool's stale queue read races the import | the good release is blocklisted, the import record is lost, a needless redownload runs; upstream answers 404 | test | fixed |
| a second transfer beside a live one | block with remove and search: the client refused the removal (`detached`) and the search ran anyway | duplicate download | test | fixed. Deliberately conservative: a client instance deleted or disabled in Solarr (`LookupError`) also detaches, so its entries are blocked and removed but not searched; the transfer may still exist in that client. The compat queue diverges from upstream here, which answers 500 and blocks nothing when the client removal throws. |
| an add that may have reached the client recorded as refused | the worker stopped mid-call (crash, recycle after stalled calls, configuration save, shutdown); `PluginUnavailable` became `ActivationError`, i.e. "refused" | untracked download plus a duplicate grab on the next search | test | fixed: in-flight calls fail `PluginCallInterrupted` and the search ends uncertain |
| item files point at the acquisition but it is still grabbed; a retry announces nothing and leaves the superseded file | `_record_files` commits per item before `store.update`; that update raising (lock timeout), or a crash in the window, then `_import_completed` treating "recorded for me" as "done and announced" | no ImportCompleted (notifications, analysis, compat events); the old file of an upgrade under a new name stays on disk untracked; the old subtitles stay | read | open |
| the database describes the old file after its bytes were replaced | `os.replace(staged, destination)` before any record write; crash before the records | wrong quality/size recorded until a re-poll, permanent if the transfer is removed first | read | open |
| a running transfer marked failed for good | qBittorrent answers "unknown to the client" (e.g. still loading after a restart, async add), or SABnzbd moves a job from queue to history between its two reads; `_update(FAILED)` is terminal | transfer runs unowned; on SABnzbd a regrab starts a duplicate job | test | fixed: adapters flag an unlisted transfer `missing`, and it stays grabbed for 15 minutes from the first miss in this process before it fails (upstream's `StopTrackingMissing` fails nothing; failing it later frees its items for a search) |
| a pack import that cannot be placed retries forever | permanent placement failure keeps the entry grabbed | log/queue noise, items live | test | fixed: still retried each poll (a disk-full spell clears), but the reason is logged once when it first appears and health's live `host:imports` check names the acquisition and file after an hour. A single-file placement failure is retried the same way |
| two overlapping transfers for one item | reservations key on the **requested** items but the record takes the **chosen** release's items (a season pack), and `_queued_files` is not re-checked before dispatch; up to four searches plus RSS run at once | wasted bandwidth; the later import is an upgrade or a refusal | test | fixed: one automatic dispatch per target at a time, from a second judgement of the accepted releases (queue and disk read again) to the commit |
| `delete_data` on a partially imported pack deletes files `item_files` still records | the grabbed branch of `_remove` skips `_library_file_among`; only bites when the client saves inside a library root | library files lost | test | fixed: the grabbed branch reads the transfer's files first and leaves a transfer holding a library file in the client, as the imported branch does; a transfer that lists no files (not completed, or none visible) is left too once any of its files were imported |
| the last history state of a removed or marked-failed entry is "grabbed" | `store.remove` and `mark_failed` append no row | history cannot explain why it went | read | open (Later) |
| the global write lock held through a cross-filesystem copy | `_place` falls back to `shutil.copy2` under the write lock | every host write stalls for minutes | read | accepted |

---

## 4. Download transfer (client side) and imported-transfer removal

`solarr_plugin_api.DownloadState` (`queued`, `downloading`, `completed`,
`failed`), read through `DownloadClientService`. ADR-0071 adds
`seed_goal_met` (`None` when unknown), `completed_downloads.py` (automatic
removal) and `unused_transfers.py`.

**Invariants.** A transfer is removed with its data only when finished, when no
other entry still downloads it, and when none of its files is a library file's
own name (`_release_transfer`, under the transfer lock). The automatic pass
re-checks under the lock that an imported entry is still bound
(`require_imported`).

**Reachable invalid states.** A regrab racing a removal of the same finished
torrent is recorded in ADR-0071 and not locked against. The transfer marked failed for
good, above, is the
client-visibility gap.

---

## 5. File organization

`file_organization.py`, `storage/file_organization.py`, tables
`file_organization_operations`, `file_organization_entries`; ADR-0052.

**States.** Operation: `previewed → queued → running → completed | partial |
interrupted`; `partial`/`interrupted → queued` on retry. Entry `status`: ready,
unchanged, blocked, moved, failed. Entry `phase` (the recovery cursor):
`planned → publishing → recorded → completed`, plus a frozen record snapshot and
the source's `(device, inode, size, mtime_ns)`.

**Invariants.**

- O1. An entry's records point at the source until `commit_repath` moves all
  of them in one transaction.
- O2. The destination is created with `link`, never overwriting. The source is
  unlinked only after the repath commit, and only while its identity still
  matches.
- O3. Only `partial`/`interrupted` can retry; `completed` is terminal.
- O4. Every per-entry effect runs under the write lock with a snapshot
  compare-and-set.

| From | Trigger | Guard | To | Boundary |
| --- | --- | --- | --- | --- |
| — | `preview` | location under root, source identity, no destination, readings present | previewed; entries ready/blocked | one transaction |
| previewed | `apply` → `accept` | entries ready | queued + job | one transaction, then `schedule_stored` |
| partial / interrupted | `retry` | selection not empty | queued | same |
| queued | `_execute_operation` | — | running | own transaction |
| entry planned | `_move`: identity, `validate_entry`, `mark_publishing` | snapshot CAS | publishing | commit, then `link` + directory fsync |
| publishing | `commit_repath` | snapshot CAS | recorded | one transaction; `ItemFileChanged` |
| recorded | `_cleanup_source` | no record at the source; destination identity matches | completed / moved | unlink + fsync, subtitles, commit |
| any entry | `LookupError`/`OSError`/`ValueError` | — | failed (phase kept) | — |
| running | loop end | all moved? | completed / partial | no CAS on the operation |
| queued / running at boot | `_reconcile_startup` → `_reconcile` per phase | disk evidence | completed / interrupted | completes forward |

**Reachable invalid states.**

| State reached | How | Impact | Confirmed | Status |
| --- | --- | --- | --- | --- |
| entry stuck at `recorded` with a second, unrecorded hardlink at the old name | the destination's size or mtime changes (tag editor, `touch`) between link and cleanup or while the host is down; the identity includes mtime, so `_cleanup_source` and `_reconcile` refuse for good | duplicate in the media server; bytes never freed by a later delete, which unlinks only recorded paths; no data loss | test | fixed: after publication, cleanup and reconciliation compare (device, inode) only, since both names are one inode; the whole identity still guards the source before publication |
| operation stays `queued` | `schedule_stored` raises after `accept` committed; it raises only once the job service has shut down | none: the next start reconciles it | read | accepted (cleanup compensates the same failure; organization relies on restart) |
| every organized file re-probed by ffprobe | `commit_repath` does not move the `media_info` row, which is keyed by path | a library-wide re-probe after a bulk organize; previews block media-naming entries until then | read | accepted (self-correcting; the media-naming gate is the safe side) |

---

## 5a. Multi-part publication journal (ADR-0091)

The journal (`storage/import_journal.py`, migration `0062`), the publisher
(`import_publication.py`) and their use by automatic imports
(`unit_import.py`, `acquisition_import.py`) and, as manual entries, by imports a
person starts (migration `0064`). Automatic import uses it only for a unit with
more than one part, or one that replaces a multi-part asset; a single-file
import replacing a single file stays on section 3's path. A release of several
titles or items in which any unit needs the journal is held: an acquisition has
one open entry.

**States.** `phase`: `staging → publishing → retiring → done`, plus
`rolled_back` (reachable only from `staging`) and `unresolved` (recovery found
evidence it cannot match). `done` and `rolled_back` close an entry and delete
its part rows; every other phase is open, `unresolved` included.
`ImportJournalStore` refuses any other move, and a second open entry for one
acquisition, item or path. A download keeps one `rolled_back` entry: its next
`begin` replaces it, and `done` entries are kept. A file's identity here is its inode and size; the
device number is left out, since some filesystems change it at a restart.

**Invariants.**

- M1. Once `publishing` commits, nothing rolls back, even after a crash.
  Recovery completes the remaining parts from the recorded staged files.
- M2. The inventory update, the acquisition's transition to `imported` and the
  move to `retiring` commit in one SQLite transaction. No unlink happens before
  that commit.
- M3. A superseded part is unlinked only if no current record names its path,
  its identity still matches and it is not the same file as a published one (a
  mount that aliases names would delete the new file). A symbolic link there is
  left and noted; one at a destination the unit reuses is replaced, its target
  untouched. Unmanaged files
  (`cover.jpg`, `metadata.json`) are never touched, and no folder is removed.
- M4. Reconciliation runs at startup before `acquisition_monitor.start()`, and
  in `import_completed`, under the transfer lock, before the client's status is
  read into the acquisition. The monitor also retries entries left `retiring`
  after their acquisition was imported, and repeating a manual import reconciles
  its entry first. While an entry is open: a missing-file
  scan skips its title; Organize (preview, apply, retry), library removal that
  deletes files or one item's record, and moving the title to another folder
  refuse it, saying why; stalled-download handling leaves its download alone;
  no other import, manual or automatic, takes its items or names; and it does
  not begin while the title's files are being organized or removed.
- M5. The source and staged paths of an open entry count as library files for
  unused downloads and transfer removal, and no transfer whose entry is open is
  removed. Destination and superseded paths are protected only as far as a
  record names them.
- M10. A title is removed without its files in any open phase, under its
  transfers' locks (refused while one is held): no file is touched and the
  entry is deleted in the removal's transaction. The offline CLI refuses.
- M6. A free name is taken by `os.link` and the staged name then unlinked, so a
  file that raced in is never overwritten (`unresolved`); without hard links
  the name is checked and the file renamed. Only a recorded superseded part is
  overwritten, with `os.replace` (unlike file organization, O2, because one
  chapter may take another's name). Its bytes are gone once that happens, which
  is why nothing rolls back after `publishing`. A crash between link and unlink
  leaves both names on one file: recovery accepts the destination and unlinks
  the staged name, and so does closing the entry.
- M11. A manual entry has no acquisition. Its `inventory_json` is what the
  records will say, frozen at `begin`; its retiring commit records the files
  from it and changes no acquisition; what would be noted on one is logged and
  returned. A lock of its own key stands for the transfer lock: the import
  holds it from before the entry exists, and every finisher and title removal
  takes it. Where M4 says an acquisition is left alone, there is none.
- M7. Every staged file and its folder are fsynced before the entry can enter
  `publishing`, a linked file too, since a fresh download may not be on disk
  yet. The destination folders are fsynced before the records name the new
  files. A filesystem that cannot fsync (some network mounts, for a folder)
  is passed; a failed write is not.
- M8. Destinations of one unit differ even ignoring case and Unicode form.
- M9. The destination folders are made before the entry is committed, so a root
  folder holding an open entry is empty only when its drive is away.

| From | Trigger | Guard | To | Boundary |
| --- | --- | --- | --- | --- |
| — | `begin`: a unit with more than one part, or replacing one (a download's, or a person's import) | root present; every destination in a folder below it, reached through no link; none another item records; each destination absent, the part's own source file, or a superseded file no other item records (else refused with nothing made or written) | staging | journal rows with every planned name committed before any file is written; then parts linked or copied under those temporary names, outside the write lock |
| staging | a part cannot be staged, such as on a full disk | — | rolled_back | deletes its temporary names, trying every one; stays staging if one remains |
| staging | `publish`: revalidation | all parts staged and their identities recorded; each destination absent, the staged file itself, or a superseded file no other item records | publishing | `WriteCoordinator` |
| staging | revalidation or the caller's check refuses | — | rolled_back | nothing published; temporary names deleted |
| publishing | each part | destination already holds the staged identity; else staged identity matches and the destination is absent (link, unlink) or a superseded part with its recorded identity (replace) | publishing (advance) | per part |
| publishing | a file takes a free name between the check and the link | — | unresolved | it is not overwritten |
| publishing / unresolved | a manual entry's inventory cannot be read | — | unresolved | before any file moves |
| publishing | every part in place | — | retiring | one transaction (M2) |
| retiring | after that commit | — | done | unlinks each superseded path M3 allows, skips the rest, notes a failed unlink on the entry; unlinks nothing if a published file cannot be read; if a published file is missing and a superseded one is absent, notes that the replaced files could not be checked and logs their paths |
| staging | recovery | — | rolled_back | deletes only its own recorded temporary names |
| publishing | recovery finds no matching evidence for any part | a foreign file at a destination, or a missing or changed staged file with no matching destination | unresolved | every part is judged first, so nothing is replaced or deleted |
| publishing | recovery finds the target gone | — | unresolved | nothing recorded or deleted |
| any open | recovery | root folder unavailable | unchanged (waits) | — |
| unresolved | recovery | every part is accounted for again | publishing | — |
| unresolved (manual) | the manual import is repeated | every part is accounted for again | publishing | the lock of its key |
| unresolved | the acquisition is removed | — | entry deleted with the acquisition | every file and the transfer's data left in place, records unchanged; the answer's `left_behind` says what may be left in the folder (two releases, temporary files), `detached` that the client was not told when the data was asked to be deleted; the log has the paths |
| any open | the title is removed without its files | no transfer of its imports is held (`409` otherwise) | entry deleted with the title | every file left in place, the paths logged |
| staging / publishing / retiring | the acquisition is removed | reconciled first, under the transfer lock; refused if still open (`409`, compat queue and blocklist refuse before blocking) | closed, then removed; or unchanged | — |

An error other than a refusal once `publishing` has committed, such as a denied
rename or a failing commit step, leaves the entry open for the next
reconciliation, with the reason as its message until it moves on. A failing
retirement keeps its reason the same way.

`ImportCompleted` is published by the run that commits the records, once that
commit is on disk. A process that dies between the two announces nothing, and
recovery of a `retiring` entry does not announce it again: notifications for
that import are lost rather than repeated, and the media analysis pass reads
the files later. A finish by recovery imports no subtitles from the transfer,
and subtitles of replaced files are removed only by the run that unlinks them.

**Reachable invalid states.** A media server that scans during `publishing` can
see old and new files together. A filesystem that changes inode numbers across
a remount (some FUSE filesystems) leaves an interrupted entry `unresolved` with
nothing deleted. A crash between making the destination
folders and committing the entry leaves them empty.

---

## 5b. Item file presence: present, incomplete, missing (ADR-0091)

A file record (`item_files`) holds its files in `item_file_parts`, each with a
`missing` flag. The presence state is read from the primary parts' flags.
`MissingFileScan` (`missing_files.py`) sets and clears them after a title's
catalog refresh (ADR-0078).

| State | Condition | Behaviour |
| --- | --- | --- |
| present | no primary part flagged missing | — |
| incomplete | a primary part flagged missing | counts as present for the Wanted lists; stays monitored; searched for again once its files have been gone for a day; the native API reports `incomplete` and each part's `missing` |
| missing | every primary part gone from disk | not a resting state: the scan forgets the record and applies the unmonitor policy, as for a single file (ADR-0078) |

- P1. `ItemFile.incomplete` is true whenever any primary part is flagged
  missing. The scan never flags a single-file record: it forgets it or leaves it.
- P2. A scan compares every part, supplemental ones too, with its flag, so a
  restored part is noticed when no file is absent. A title whose records all
  match the disk costs one read of its records and one `lstat` per part, and no
  write.
- P3. A supplemental part never decides the state. It is left on disk when its
  record is forgotten.
- P4. A part is gone only when `lstat` finds nothing and its drive is known to
  be there (ADR-0078, Decision 4). Otherwise its flag is left as it was; a part
  that `lstat` finds has its flag cleared.
- P5. An `incomplete` item is never unmonitored. Nothing restores only the
  missing files. Once each has been gone for a day (`missing_since`) and a scan
  right before still finds them gone, the automatic search and RSS sync look for
  the whole item, and a release no worse than what is left replaces it
  (ADR-0091, "Automatic repair"). Before that, only the usual upgrade rules apply.
- P6. A flag change writes only the flags, keeps the header's path and size, and
  publishes `ItemFileChanged`.

| From | Trigger | Guard | To | Boundary |
| --- | --- | --- | --- | --- |
| present | scan finds some primary parts gone | scan allowed | incomplete | flags written under `WriteCoordinator` |
| present | a file removal (ADR-0088) deletes a primary part and fails on another part | — | incomplete | deleted parts flagged; the record keeps every part |
| present / incomplete | scan finds every primary part gone | scan allowed | missing | record forgotten, unmonitor policy applied, one `WriteCoordinator` hold |
| incomplete | scan finds a part back | scan allowed | present (or still incomplete) | that part's flag cleared |

A scan is allowed when the title has a root folder that is present and not
empty, and no organization, removal or unfinished import (section 5a) names the
title. The root folder and these operations are checked again, and each record and its parts
read again, under the `WriteCoordinator` hold that writes.

**Reachable invalid states.** Two records can rest flagged in every primary
part. A removal that deleted every primary part and failed on a supplemental one
leaves one until the next scan forgets it. One flagged part that the disk then
says nothing sure about (unreadable, or its share unmounted) keeps one while the
others are gone, until the disk answers.

---

## 6. Cleanup scan

`cleanup.py`, `storage/cleanup.py`, tables `cleanup_scans`,
`cleanup_candidates`, `cleanup_exclusions`.

**States.** Scan: `queued → running → completed | failed | interrupted`.
Candidate status is a stored verdict (candidate, protected, watched, young,
unknown, unmatched, ambiguous), overlaid on every read by `_current` with
`unavailable`, `stale` or `excluded`. Cleanup never deletes files.

| From | Trigger | Guard | To |
| --- | --- | --- | --- |
| — | `start` → `create` (one per connector) | no active scan for it | queued + job; a scheduling failure fails it |
| queued | `mark_running` | CAS from queued | running |
| running | `complete` | CAS from running | completed |
| active | `fail` | no-op if terminal | failed |
| active at boot | `interrupt_active` | — | interrupted; its job reads `failed`, "interrupted by host restart" (decision below) |

**Reachable invalid states.**

| State reached | How | Impact | Confirmed | Status |
| --- | --- | --- | --- | --- |
| a re-added title silently excluded | `cleanup_exclusions` survive target removal; target keys come from external ids | an excluded title never shows as a candidate again | test | fixed: target removal drops its exclusion in the removing transaction |
| scan stays `running` | its `fail` write itself fails | that connector refuses new scans until restart | read | accepted (restart heals) |

**Decided.** A scan, a file-organization operation and a search
operation keep their own state beside their job's rather than reading it.
Their states say more than a job's can (`previewed`, `partial`, a scan's
expiry, a search's `uncertain`), and the job is the execution record: it has
no `interrupted` state, so a restart writes it `failed` with the message
"interrupted by host restart" while the domain row reads `interrupted`. No
native route shows a job's state, so no reader sees the two side by side;
`tests/test_cleanup.py` pins that a restart writes both.

---

## 7. Media reading

`media_analysis.py`, `media_info.py`, table `media_info`. Derived on read
(`FileState`): pending, analysed, failed, skipped, missing, off, from the stored
size and mtime against a fresh `stat`. A reading saved against a path that has
since moved becomes an orphan until the hourly prune. Correct by construction;
no open issue.

---

## 8. Plugin instance, worker and call

`lifecycle.py` `PluginInstanceService`, `plugin_channel.py`
`HostPluginChannel` (built-ins on `ThreadPluginChannel`, other plugins on
`ProcessPluginChannel`), table `plugin_instances`; ADR-0067 and its
amendment. The worker states below are `ProcessPluginChannel`'s; a built-in
has no worker, is starting until its factory returns, and its stalled calls
count as failures without a restart.

**States.** Instance: `enabled` is stored; `starting`, `running`, `unavailable`
and `broken` (`failures ≥ 2`) live in memory (`_starting`, `_running`,
`_unavailable`, `_versions`). Worker: spawning (`ready` unset) → ready → stopped
(`_fail`: backed off) → replaced by the next `call` after `restart_at`. Call:
registered → sent → answered | expired (late answer → `on_late`) | interrupted.

**Invariants.**

- P1. Saves are compare-and-set on `_versions`; activation runs outside the
  write lock.
- P2. At most one worker is active for a generation; a failed startup attempt is
  released before that generation is retried, and a released generation fails its calls.
- P3. A call failed by `_fail` while in flight raises `PluginCallInterrupted`; a call
  refused before it was sent raises plain `PluginUnavailable`.

| From | Trigger | Guard | To |
| --- | --- | --- | --- |
| — | `_realize` at start | enabled | starting → retrying with bounded backoff → running / unavailable |
| running | `_persist` | `_versions` unchanged | new generation; the old one released |
| any | `remove` | — | gone; generation released |
| worker ready | supervisor: deadline + grace, a full pool of stalls, or EOF | — | stopped; in-flight calls interrupted |
| worker stopped | `call` | `now ≥ restart_at` | replacement starting (`PluginStarting`) |

**Reachable invalid states.**

| State reached | How | Impact | Confirmed | Status |
| --- | --- | --- | --- | --- |
| see Acquisition | — | — | test | fixed |
| `KeyError` (500) on instance list routes | `_status` tested `key in _unavailable`, then indexed it; a save or activation popped it in between | transient 500 | read | fixed (single read; no regression test, the window is two bytecodes) |
| host-caused unavailability counted as an indexer failure; a status row for a removed indexer | "plugin channel stopped"/"generation released" become `ActivationError` and reach `record_failure`; `forget` on removal can run before an in-flight search fails, which then saves a row with no foreign key, inherited by a re-added indexer with the same key | spurious back-off; a re-added indexer starts disabled | test | fixed: `PluginUnavailable` reaches searches and feed reads as itself and records no outcome; `forget` tombstones the key until an indexer is added under it again |
| an instance unavailable until restart or re-save | `_unavailable` was cleared only by `_persist`/`remove`; a startup activation that missed its 15 s deadline on a slow boot was never retried; disabled instances were activated too | indexer or client silently unused | test | fixed: enabled instances retry twice with bounded cancellable backoff; disabled instances are skipped |

---

## 9. Account and session

`accounts.py`, `storage/accounts.py`, tables `users`, `user_sessions`;
ADR-0054.

**States.** Host: setup required (`count() == 0`) → configured. Session: live →
idle-expired (30 days) | revoked (row deleted). The role is read live through a
join, so a demotion applies on the next request.

**Invariants.**

- U1. A password change, role change or removal revokes that user's sessions
  (keeping the caller's own on a self-change).
- U2. A session is opened only with the password stored when it is added: `sign_in`
  re-checks the hash under the write lock.
- U3. The first administrator is created once (`create(first_only)` checks
  under the write lock).

| From | Trigger | Guard | To |
| --- | --- | --- | --- |
| — | `sign_in` | password verified (outside the lock), stored hash unchanged (inside) | live session |
| live | `principal` | idle < 30 days | live (touched at most once a minute) |
| live | idle > 30 days | — | expired (deleted) |
| live | `update` (password/role), `remove` | — | revoked: sessions deleted **before** the new hash is written |
| live | `close_session` | — | revoked |

**Reachable invalid states.**

| State reached | How | Impact | Confirmed | Status |
| --- | --- | --- | --- | --- |
| a live session for a password that was just changed, or a user just removed | the login route verified outside the lock and added the session later with no re-check; a successful sign-in returns its throttle slot, so retries were unbounded | someone holding the old password keeps access after the change | test | fixed |
| new password with the old sessions still valid | the hash update and the session deletion are separate transactions; a failure between them | same, after a partial failure | test | fixed by ordering (sessions first: a failure only signs out) |
| two concurrent own-password changes with the same old password both succeed | `change_own_password` verifies outside the write lock, then `update` | last write wins; both revoke every other session, so no session leaks | read | accepted. `authenticate` has no production caller since `sign_in`; tests still use it |
| a revoked session receives change-feed notices for up to one idle period | the stream re-checks revocation per idle period (`api.py` event stream) | notices carry scope names and keys only | read | accepted |

---

## 10. Host lifecycle

`api.py` `lifespan`. Constructing → runtime set → background loops started
(monitor, health, scheduler, analysis) → serving → shutdown → lease released.
Startup order matters and holds: database lease, `recover()`, then
`JobService` (the order is no longer load-bearing for searches).

**Reachable invalid states.**

| State reached | How | Impact | Confirmed | Status |
| --- | --- | --- | --- | --- |
| queued jobs run against a stopped plugin channel | shutdown stopped the channel first, then `jobs.shutdown()` drained queued work, and the scheduler stopped later | spurious failed jobs and indexer failures at every restart | test | fixed: producers stop, jobs and notifications drain, then the channel closes |
| plugin workers and the engine leaked | a startup exception after services were built, before `app.state.runtime` was set, skipped their shutdown in `finally` | matters to an embedder or test re-running the lifespan; daemon processes die with a standalone host | test | fixed: cleanup owns each resource from construction and cancels and joins activation retries |

---

## 11. Provider back-off

`provider_status.py`, table `provider_status` plus an in-memory cache. The
states are `BackoffState`, derived by `backoff_state()`: healthy
(level 0) → failing within grace → disabled (`disabled_until > now`) → expired
(from `disabled_until` on: asked again by `blocked()`, the same outage to
`record_failure()`) → healthy on success. Removal `forget`s it and tombstones
the key until an instance is added under it again.

## 12. Search sweep item and scheduled task

`search_sweep.py` (`search_sweep_items`: no row = never searched; a row =
backing off with `attempts`, `next_due`, `dated`) and `scheduler.py`
(`scheduled_tasks`: `last_finished IS NULL` = running or interrupted). One
scheduler pass at a time. No open issue beyond the shutdown back-off noted
under Search operation.

## 13. Change feed

`changefeed.py`. Subscriber: attached → buffering (drop-oldest at 256) →
detached. `seq` is assigned under the lock but offered outside it, so
concurrent publishers can deliver out of order, and `dropped` is never
surfaced, so a dropped notice is not recovered until the client refetches on
reconnect. Low impact; accepted.

## 14. Catalog refresh and repair

Refresh fetches outside the lock and merges under it (`library_writes.py`).
Two refreshes of one target are last-commit-wins, so an older answer can
overwrite a newer one, but the catalog stays consistent because the refusal
check re-runs under the lock. `catalog_generation` is bumped by triggers inside
the writer's transaction and read in the same snapshot as the rows. Repair runs
offline under the database lease in one transaction. No open issue.

## 15. Artwork cache

`artwork.py` (ADR-0038). Per provider URL: absent → fetching (a per-digest
`threading.Lock` in `_in_flight`, re-checked inside) → cached (one file,
written to `.pending` and renamed into place, so a torn write is never a hit).
A failed fetch is remembered for 60 s: no answer from the image
host (a timeout, no connection, a 5xx, 408 or 429) fails every URL on it at
once, and a 4xx or an answer that is not an image fails that URL alone; then
one request probes while the rest keep failing, and a success clears the host. `LocalPosterIndex`
memoizes the chosen file per folder on the folder's `mtime_ns` and never caches
bytes; `PosterDirectory` is an LRU of search answers that falls back to a
provider lookup.

| Reachable invalid state | Evidence | Owner |
| --- | --- | --- |
| While a provider's image host is down, every poster request holds a worker thread for up to 10 s, and nothing remembers the failure: a library page's posters fill FastAPI's 40-thread pool (sync routes) or, over HTTP/1.1, the tab's six connections, so the page's own API reads wait behind them | test | fixed; the first wave of an outage remains |
| `_in_flight` keeps one lock per URL ever fetched; a crash between write and rename leaves a `.pending` file | read | accepted: a lock is bytes per title, and the cache is derived (ADR-0038) |

## 16. Web client lifecycles

**Change feed client** (`frontend/src/api/live.ts`): connecting → live (any
byte) → reconnecting (error or clean end; the session is read again, then the
stream reopens after 3 s, the generated client backing off on failures) → live.
Notices are coalesced for 250 ms into one invalidation per read. The top bar says
*Reconnecting* only while the session cannot be read either: with a host that answers,
a feed that a proxy holds back or cuts shows nothing and the pages poll.

| Reachable invalid state | Evidence | Owner |
| --- | --- | --- |
| Notices published while the stream was down are gone (ADR-0037), and on reconnecting → live only the activity read catches up (`activity.ts`), so an open queue, library or title page keeps showing what it read before the gap until something else refetches it | test | fixed: a reconnect refetches the reads on screen once |

**Session gate** (`shell/session-gate.tsx`, `api/query-client.ts`): pending →
accepted | refused | unreachable. Data the host last answered wins over a
failed refetch, so a blip is not a sign-out; any query or mutation refused
with 401 reads the session again, and a refused session forgets every cached
read. No invalid state found.

**Background activity** (`api/activity.ts`): one cursor per signed-in stretch,
reads serialised through one promise chain, at most ten catch-up pages per
read and a re-ask when still behind; the first answer is history and never
announced. No invalid state found.

**Held edits and leave guard** (`features/quality-sizes-page.tsx`, the only
`useBlocker`): idle → blocked (asked) | waiting (a save is out) → proceed or
reset; a landed save or a refetch that leaves nothing unsaved lets an asked
leave through. Browser Back is blocked after the address bar moved
(TanStack history). No invalid state found.

