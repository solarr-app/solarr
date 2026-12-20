# ADR-0063: Background activity is a cursor read, nudged by the change feed

Status: accepted (2026-10-11), amended 2026-10-20 (see Amendment). Finding:
walkthrough R10 (background activity is invisible unless a page is open).
Amends [ADR-0037](0037-native-change-feed.md); extends
[ADR-0062](0062-per-account-interface-preferences.md).

## Problem

The host grabs, imports, fails and searches in the background, and nothing in
the UI says so unless Downloads or History is open. R10's design note asks for
notices on every page whether or not the stream works: a host read with a
"since" cursor so nothing is missed or shown twice, pushed over SSE when it is
connected, polled every 10–15 seconds while the tab is visible otherwise
(a shared-hosting deployment delivers updates by polling, [see the proxy
guide](../proxy-streaming.md)), and
caught up through the cursor after a reconnect.

ADR-0037 Decision 2 says the feed names a scope, never a payload, and
Decision 5 says `seq` is not a cursor because there is no history to resume
from. Notices need content and a resumable position.

## Decision

### 1. The events come from records the host already keeps

`GET /api/v1/activity` (`readActivity`, `library.read`) answers
`{cursor, more, events}`. There is no event table:

- **grabbed, imported, failed** are acquisition transitions in the
  append-only `acquisition_history`. Only a change of state is an event: an
  update that repeats a state is a progress message. A `failed` row whose
  acquisition has no release is a search that found nothing, not a failed
  download, and is not an event.
- **searching** is a row in `search_operations`, timed by its job's creation.
- What is in progress is not in this read (see Amendment).

Each event carries its kind, time, target (`owner`, `key`), title, item labels,
the acquisition for a download link, and a failure's reason. Names are resolved
when read, through the read model; a title removed since is named by its
release, with no target. A search for a removed title is dropped. Nothing
grows, so there is no retention to bound.

Limit: history keeps only a transition's state, reason and time. When the
download itself was removed from the queue since, its transition is still
news to a reader behind the cursor, so the read keeps it (an outer join) but
cannot name it: it answers an empty title, no target and no acquisition, and
the client shows "a download removed since" with no link. A first read is
history, and there such a transition (often a search that found nothing,
since cleared) is left out.

Searches in progress (`GET /api/v1/search-operations` without `target`) read
unfinished jobs through `ix_jobs_state` (migration 0036), by the unfinished
states rather than "not terminal", so they touch only the few live jobs and
not every job ever recorded.

### 2. The cursor is two high-water ids

The cursor is `"<transition id>.<search job id>"`. SQLite has one writer at a
time, and a row's integer id is assigned inside the transaction that commits
it, so a row with a larger id becomes visible only after every smaller one has.
The read takes both heads first, then only rows at or below them, inside one
snapshot (`read_snapshot`). A row committed during the read lands above the
returned cursor and is answered by the next read: none is skipped and none
twice. `limit` bounds each source separately, so one answer holds up to
twice `limit` events. An answer cut at `limit` resumes after its last row in each source
(`more: true`); a source read in full jumps to its head, so filtered rows are
not scanned again. Without `since`, the answer is the latest events and the
current head: a reader starts from "now".

Limit: the transition and job tables have no `AUTOINCREMENT`. Catalog repair
(`catalog_repair.py`) deletes history and job rows of repaired acquisitions;
if it deletes the newest rows, a later row can reuse an id at or below a
cursor already answered, and that one event is not notified. Repair is a
rare, explicit maintenance command and the event is still in History, so this
is accepted rather than paid for with a table rebuild.

### 3. The feed carries a nudge, not the events (amends ADR-0037)

A new scope, `activity`, is published with every acquisition fact
(`AcquisitionGrabbed`, `AcquisitionUpdated`, `AcquisitionRemoved`,
`ImportCompleted`) and with the new domain event `SearchOperationChanged`,
which the search coordinator publishes when a search is created, when its
run ends, when it is cancelled (a queued search cancelled never runs) and when
it times out. Without the last two the indicator would say "running" until the
next unrelated nudge. Like every scope it names a read to ask again; the client asks the
activity read with its cursor. Decision 2 of ADR-0037 therefore stands: the
events have one source and one path, whether pushed or polled, and a reader that
missed nudges (slow buffer, dropped stream) loses nothing, because the cursor,
not the feed, is the resumable position. `seq` stays a diagnostic.

Rejected: events in the feed payload. Two delivery paths (stream rows and
polled rows) would need de-duplication across them, and a reader behind a
buffering proxy would see a different account than one on the stream.

### 4. The client: one tracker, three triggers

`frontend/src/api/activity.ts` holds the cursor. Reads are serialised: a nudge
during a read waits and asks from the cursor that read answered. Triggers are
the `activity` notice (invalidating its query key), a poll every 12 seconds
while the stream is not `live` (including `connecting`, which is what a
buffering proxy looks like), never in a hidden tab, and a catch-up read on
`reconnecting → live` and on the tab becoming visible. The first answer fills
the recent list but is never toasted: history from before the page loaded is
not news. A catch-up follows `more` for at most 10 pages, then asks again
once that read settles, so a long-hidden tab catches up without one
unbounded read. The recent list is newest first by time across both sources.

A hidden tab on a live stream still reads on each nudge, so its routine
toasts can pass (5 s) before anyone looks; failures persist until dismissed,
and every event stays in the recent list.

### 5. Toasts, the indicator and mutes

- Events arriving within 1.5 s are grouped by kind and title into one toast
  ("3 releases grabbed for Show X"), one polite `status` region per toast.
  Grabs and failures link to Downloads filtered to the title; imports link to
  the title. Passing toasts leave after 5 s (paused on hover or focus); a
  failure stays until dismissed and is never pushed out by routine toasts.
  Past three failures, every failure joins one persistent summary ("4
  downloads failed") linking to Downloads filtered to failed; a broken client
  failing a dozen downloads would otherwise cover the page. With more than
  one toast, "Dismiss all" clears them.
- Every toast in the app, save receipts included, draws into one shared stack
  at the foot of the viewport, so receipts and notices stack instead of
  covering each other.
- Messages are whole sentences with placeholders ("Searching for {subject}",
  the subject a link inside it), and item labels are joined by the locale's
  list format, so a locale can reorder both.
  Toasts do not move, so reduced motion has nothing to reduce.
- **Searches are not toasted.** What is running is the top-bar indicator's to
  show; RSS sync and the missing-item sweep run searches all day, and a toast
  for each would interrupt constantly.
- **On Downloads, grabs and imports are not toasted.** The page shows those
  rows changing live, and its row-action notices already report what the
  reader just did there. Failures still toast.
- The indicator sits in the top bar's activity slot: a button that
  shows how many searches and downloads are in progress and opens a non-modal
  panel ("In progress", links to Downloads and History). React Aria owns
  keyboard and focus; pressing the button again closes the panel.
- Settings → Interface offers "A release is grabbed" and "A release is
  imported" (checked is shown). Each box patches only `notices.muted`
  (`["grabbed" | "imported"]`, ADR-0062 merge patch; a list replaces). Failures
  cannot be muted: they are the one notice that needs a person, and the strict
  model refuses `"failed"`. Muted events stay in the activity list.

## Consequences

- Native API gains `readActivity`; the preferences document gains
  `notices.muted` (default `[]`, no version bump).
- Every acquisition update now also nudges `activity`; the read is an indexed
  range scan above the cursor, cheap at nudge frequency.
- Notices reach a polling reader up to 12 s late, as R10 accepted.

## Amendment (2026-10-20): the panel shows only what is in progress

The panel's "Recent" list was mostly routine sweep searches burying the grabs
and imports it was meant to show, and Downloads and History already list
those. The panel now shows only work in progress, read from the general
endpoints the rest of the UI uses:

- **Searches**: `GET /api/v1/search-operations` without `target` answers every
  unfinished search across the library, oldest first. Search operation
  responses now carry `title` and `item_labels` (null and empty once the title
  is gone), named through the read model like queue rows. The client keys this
  read under `activity`, so the `activity` notice that a search sends when it
  starts and ends refreshes it.
- **Downloads**: the queue read the Downloads page uses, filtered to `grabbed`
  with `current`; queue notices refresh it. The panel lists ten; the count on
  the button is the queue's total.

Both are polled every 12 seconds only while the stream is not `live`.
`readActivity` loses `running` and remains the news feed for toasts alone.
Finished searches stay in the event stream and its cursor, but the client
leaves them out of the recent list, where they were never news.
