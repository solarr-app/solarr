# ADR-0088: library removal runs in the background and lets other work through

- Status: accepted
- Date: 2026-12-27
- Issue: [#78](https://github.com/solarr-app/solarr/issues/78)
- Scope: `solarr.library_removals`, `TargetRemovalService`, `/api/v1/library-removals`,
  `solarr removal`, the Library's removal actions
- Amends: [ADR-0045](0045-opt-in-managed-library-file-deletion.md) (how a title's files
  are deleted, and which route the Library page uses)
- Builds on: [ADR-0076](0076-one-transaction-per-host-write.md) (one transaction per host write)

## Context

The Library removed a selection in one request that answered when every file was gone. A
large series outlasted browser and proxy timeouts, and the page then reported a failure
while the host kept deleting. One title's files were also deleted inside one host write,
so every other write waited for the whole title. A signed-in session writes its last-used
time once a minute, so reads could wait with it.

## Decision

1. **A title's files are deleted in two passes.** All but the last recorded file are first
   unlinked, each in its own host write, with a short pause between files so a waiting
   write gets the lock. Then the removal of ADR-0045 runs unchanged in one write: files
   already gone count as missing, the last file and any imported meanwhile are deleted, a
   file that failed is tried once more, and only then does the title go. A title with one
   file therefore goes in one write, with no gap for an import to land in.
2. **File records stay until the second pass.** Forgetting each record with its file would
   make the item look missing, and an automatic search could download it again before the
   title is gone. The missing-file scan ([ADR-0078](0078-files-deleted-outside-solarr.md))
   would forget them for the same reason, so it leaves a title being removed alone. A
   removal that stops midway, or fails with an error in the second pass, leaves the title
   and its records, and removing it again finishes the job. If a file is gone by then, the
   title is unmonitored: the scan will report that file missing, and nothing may download
   it again. The outcome reports `deleted` for a file either pass unlinked.
3. **The host runs removals in the background.** `POST /api/v1/library-removals` answers
   202 at once; one worker takes removals in order. An unexpected error fails that title,
   is logged, and the rest continue. Shutdown stops at the next file.
4. **Removals live in memory.** The newest 20 finished ones are kept, and every one
   that finished within the hour, so that whoever follows one can read how it ended.
   `JobService` does not resume interrupted jobs, so storing a removal would add only a
   record of it. It would also make starting one wait for the write lock, behind the
   removal already running. After a restart the removal is unknown, and a client that
   followed it says it stopped.
5. **Progress names only failed files.** A client polls it, and a series can have hundreds.
6. **The earlier routes stay.** `POST /api/v1/library/remove` and
   `DELETE /api/v1/library/{owner}/{key}` still answer with the final outcome and use the
   two passes. The web client uses the background route for both.

## Alternatives

- **One request per title from the browser:** a single large series still times out, and
  closing the tab abandons the rest.
- **Longer timeouts:** Solarr does not control a proxy in front of it, and the host would
  still wait.
- **Unmonitor the title while it is deleted:** a failed removal would then have to restore
  every flag, and a crash would leave them off.

## Consequences

- Another write waits for at most one file, plus the second pass. That pass finds the files
  gone but still looks up each one, so it grows with their number (about a second for 600).
  It commits once: records go with the title, and one by one only when the title stays,
  because each commit rebuilds the title's summary (14 seconds for 600).
- Between the passes, records name files that no longer exist, as they do when a file is
  deleted outside Solarr ([ADR-0078](0078-files-deleted-outside-solarr.md)).
- A restart loses the report of a running removal, not the state of the library. A crash
  or a kill leaves no time to unmonitor the title, so its deleted files can be downloaded
  again after the next scan, as they could when a removal was one write.
