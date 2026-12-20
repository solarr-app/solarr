# ADR-0035: manual acquisition overrules the profile, never the claim, and clearing a queue entry never rewrites history

- Status: accepted
- Date: 2026-08-24
- Scope: `AcquisitionService`, the durable queue store, `DownloadClientService`,
  `LibraryDetailService`, `TargetRemovalService`, native `/api/v1` daily-action
  surface
- Builds on: ADR-0021 (acquisition pipeline), ADR-0022 (decision gates and the
  durable queue), ADR-0026 (host-owned target facts), ADR-0034 (unified
  discovery and idempotent adds)

## Context

Phase 3.3 asks for the rest of the daily loop: change what is monitored, search
and grab automatically or by hand, act on the queue, review an import, recover a
controlled failure, and remove a file or a whole target — all from the browser,
over the native surface only.

The host could already start an acquisition and import a completed one. What it
could not do was show a person the search's reasoning, let them pick a release
the profile refused, clear an entry that was never going to finish, change
monitoring after an add, or remove a target without the caller knowing which
media type filed it. Every one of those gaps would otherwise have been papered
over in the browser: a client-side release list, a delete that guessed
`/movies/` or `/series/` from a kind string, a monitoring toggle assembled from
the compatibility surface. The native API is the frontend's contract, so each
gap was repaired there instead.

## Decision

1. **The manual search is the automatic search with its verdict shown rather
   than acted on.** `AcquisitionService.candidates(target, items)` runs exactly
   the same search, claim resolution and profile assessment that `start` runs —
   one implementation, shared — and returns every release with the verdict it
   got, accepted ones first and best first. A release the profile refused is
   carried with the reason it lost, because "nothing was found" and "four
   releases were found and every one is worse than the file you already have"
   are different answers that a person acts on differently. Listing writes
   nothing, so it is safe to run while reading a failure.
2. **A manual grab overrules the profile; it never overrules the claim.**
   Whether a release is good enough is a judgement a person is entitled to make,
   and `grab` records what the profile thought in the acquisition's message
   rather than enforcing it. Whether the release is *this target's release at
   all* is not a judgement: a release no claim covers is refused, because
   importing it would file the wrong file under this target's name.
   `ReleaseCandidate.grabbable` states which of the two refusals a candidate got,
   so a client can offer the first and disable the second.
3. **A grab carries the release back, rather than re-running the search.** The
   host keeps no search between the two requests, and re-searching to find the
   row a person already picked would be a different search with a different
   answer. `POST /api/v1/releases/grab` therefore takes the release the listing
   returned. `DecisionPolicy.identify` exists for the same reason: an overridden
   grab still has to file its import under a quality, and identification is
   separable from judgement.

   > Amended 2026-12-19: handing a client-supplied `download_url` to
   > the download client path created an SSRF sink and leaked indexer URLs
   > containing API keys to editors. `GET /api/v1/releases` now caches each
   > returned candidate in a bounded, TTL-expiring in-memory map (binding
   > `target`, `items`, `release`, and `indexer`) and emits an opaque `id`
   > instead of `download_url`. `POST /api/v1/releases/grab` accepts only that
   > `candidate` ID (plus optional `category`), refuses unknown or expired IDs
   > with 404, keeps entries valid until expiry so retries and multi-row grabs
   > work, and still re-judges the stored release at grab time. Entries are not
   > persisted across restart. `DecisionPolicy.identify` remains unchanged.
4. **Clearing a queue entry never rewrites what happened.** `remove` cancels the
   transfer through the owning download client, then deletes the acquisition
   row; the append-only `acquisition_history` deliberately carries no foreign
   key, so its transitions stay readable afterwards, joined to a null target
   rather than to an invented one. The record is deleted **even when the client
   refuses** — a client that is unreachable or has already forgotten the
   transfer must not leave an entry a person can never clear — and what the
   client said comes back as `detached`, so "removed" and "removed, and the
   client could not be told" are distinguishable outcomes. `deleted_data`
   reports what happened rather than what was asked: an entry with no live
   transfer, or one whose client refused, had nothing deleted, and answering
   with the request would tell a person their disk is free when it is not.
5. **A retry is a new acquisition, not a rewind.** The first attempt's
   rejections are the evidence for why it failed, and an indexer's answer today
   is not the answer it gave then. Both entries remain so the two can be
   compared.
6. **Monitoring is stated, not toggled, and target and items are one write.**
   `LibraryDetailService.set_monitoring` records the target's flag and any number
   of item flags in one critical section: "stop watching this series except the
   finale" is a single editorial act, not a burst of requests a reader could see
   half of. Both parts are optional and both default to saying nothing, which is
   what makes `PUT .../monitoring` idempotent — and idempotence is what lets the
   browser retry it.
7. **A target is removable by its opaque owner and key.** `TargetRemovalService`
   is handed a registry of owners at the composition root, next to the existing
   module builders and discovery bindings, and `remove_owned` dispatches through
   it. A client following a link from the combined library deletes what it is
   looking at without first learning which media type filed it, and `library.py`
   still reads no media kind.

## Consequences

- The native surface gains `setTargetMonitoring`, `removeLibraryTarget`,
  `listReleaseCandidates`, `grabRelease`, `removeAcquisition` and
  `retryAcquisition`, and the existing automatic search, upgrade run, import and
  item-file removal gain operation ids so the generated client can name them.
  No compatibility route is involved in any 3.3 journey.
- `DownloadClient.remove` — already in the frozen contract — is now exercised by
  the host through `DownloadClientService.remove_download`. A plugin that
  refuses is a diagnosable outcome, not a stuck queue.
- The browser's retry policy follows the host's semantics rather than a blanket
  rule: monitoring and import are retried because they are idempotent; starting
  a search, grabbing, retrying and removing are not, because a repeat would
  start a second transfer or report a completed removal as a failure.
- A failed acquisition is diagnosable from one screen — its state, the host's
  message, and every release it refused with the reason — and recoverable from
  the same one, by retry, by manual grab, or by clearing it.
- Not decided here: blocklisting. Upstream pairs "remove from queue" with
  "never grab this release again", which needs durable per-release state this
  slice does not add. Removing an entry today only removes the entry; the same
  release may be chosen again by the next search. That is left to Phase 4, and
  is recorded as a known limitation rather than hidden behind a checkbox that
  would not do anything.
