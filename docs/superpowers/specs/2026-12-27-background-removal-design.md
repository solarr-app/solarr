# Background removal and bulk selections: design

Status: awaiting approval.

## Intent

Removing titles should feel like handing Solarr a job. You confirm, the selection
clears, and you carry on, including starting another removal. Today:

1. **The request times out on large series.** `POST /api/v1/library/remove` answers
   only when every file of every title is gone. A browser or proxy can give up first,
   and the page then reports a failure while the host keeps deleting.
2. **The page is locked meanwhile.** The toolbar is disabled until that request
   answers. You can tick more titles but do nothing with them.
3. **The whole host can stall.** One title's files are all deleted inside one
   `WriteCoordinator.run`, so every other write waits. Each signed-in session writes
   its last-used time once a minute (`SESSION_TOUCH_INTERVAL`), so even plain reads can
   hang. Moving the removal to the background alone would leave this in place, and
   progress polling would hang with it.

## What you see

Confirm "Remove 3 titles":

- The dialog closes, the selection clears, and those rows dim and say **Removing…**.
  They cannot be selected. Everything else can, and can be removed too.
- A notice follows the work on every page and survives a reload:

      Removing 2 of 3 titles               Removing The Show
                                           120 of 500 files deleted

- A clean finish says "3 of 3 titles were removed." and passes after five seconds. A
  failure stays until dismissed and names each title and file with its reason.
- Removing from a title's own page works the same way: you return to the library as
  soon as the removal starts.
- If starting is refused, nothing was started, so the selection stays.

The rule for every bulk action: **a selection clears once its work has started.**

| Page | Today | After |
| --- | --- | --- |
| Library, remove | kept and locked until done | clears on start |
| Library, edit | clears on success; kept if any title fails | unchanged: quick, inside a dialog |
| Wanted, search | always kept (Sonarr parity) | clears titles whose search started; keeps refused ones |
| Downloads, remove | kept until rows leave | clears on start |
| Blocklist, Unused downloads | clear on success | unchanged |

Wanted departs from Sonarr on purpose: an explicit Solarr requirement takes precedence.

## Approaches

**A. Host-side background removal (chosen).** The host accepts the job, answers at once
and reports progress, as searches already do. It survives closing the tab and covers
one huge series as well as forty small ones. Cost: a small new API and runner.

**B. The browser sends one request per title.** No host change, but one large series
still times out, and closing the tab abandons the rest.

**C. Clear the selection and raise timeouts.** Smallest, but it cannot control a user's
proxy, and the host still stalls.

## How it works

### Deleting files without holding the host

With `delete_files`, `TargetRemovalService.remove` works in two passes:

1. **Unlink pass.** All but the last file are unlinked, each in its own write, with a 5 ms
   pause between files so waiting writes get the lock. File *records stay*. Forgetting them
   here would make episodes look missing, and an automatic search could download them
   again in the middle of the deletion.
2. **Final pass.** Today's code, unchanged, in one write. Files already gone count as
   `already_missing`, a file imported meanwhile is deleted, a file that failed is tried
   once more, and then the title goes.

ADR-0045's result is preserved: a title with a failed file stays, with that file's
record. A file unlinked in the first pass is reported as `deleted`. Interrupted midway,
the title and its records remain, and removing it again finishes the job. The
missing-file scan skips a title being removed, and a title left half deleted is
unmonitored, so that nothing downloads it again.

### Running it

`LibraryRemovalRunner` owns one worker thread, so removals run in order. An unexpected
error fails that title and is logged; the rest continue. Shutdown stops at the next
file. The last 20 finished removals are kept, and any that finished within the hour.

State lives **in memory**. `JobService` stores jobs in the database, but it marks
interrupted jobs failed rather than resuming them, so storage would add only a record,
while making "start" wait for the write lock and share a worker with other commands.
After a restart the UI says that the removal stopped.

### API

| Route | Permission | Answer |
| --- | --- | --- |
| `POST /api/v1/library-removals` | `library.manage` | 202 and the removal |
| `GET /api/v1/library-removals` | `library.read` | running and recent, oldest first |
| `GET /api/v1/library-removals/{id}` | `library.read` | one, or 404 |

Each title lists only files that *failed*, which keeps a once-a-second poll small. The
existing removal routes stay and keep answering with the final result; they gain the
two-pass deletion. The CLI gains `removal start`, `removal show` and `removal list`.

## Non-goals

- Cancelling a removal, a recycle bin, or resuming after a restart.
- Moving bulk edit to the background.
- Running two Downloads removals at once. That page still removes entries one by one
  from the browser, so its toolbar stays disabled until the run ends.

## Would make this a failure

- An episode being downloaded again because its title was half deleted.
- A removal reported as failed when it succeeded, or the reverse.
- A failed file whose record is lost, so it cannot be retried.
