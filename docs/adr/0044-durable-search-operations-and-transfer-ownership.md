# ADR-0044: automatic search is a durable operation and active transfers have one owner

- Status: accepted
- Date: 2026-09-25
- Scope: automatic acquisition, jobs, acquisition storage, native API and web UI
- Builds on: ADR-0021, ADR-0022, ADR-0029, ADR-0035, ADR-0040
- Amended by: [ADR-0067](0067-out-of-process-plugin-execution.md):
  adapter calls move from per-call spawned processes to supervised instance
  workers behind one call channel; the deadlines and late-handle rules stand;
  [typed outcomes](#amendment-typed-outcomes-2026-11-07): outcomes come from typed
  results;
  [one phase table](#amendment-one-phase-table-2026-11-07): one phase table, phase-keyed
  recovery

## Context

Automatic search was a synchronous request whose progress lived in a mounted
browser mutation. Navigation erased that progress and presented an idle Search
button even while the first request could still be deciding or adding a
download. Acquisition persistence also inserted every returned client handle as
a new active row. Production evidence therefore contained two acquisitions for
one client and opaque handle, while the old records could not establish whether
the attempts overlapped.

This decision fixes both concurrent and
sequential repeats. It does not claim distributed scheduling or exactly-once
external delivery.

## Decision

1. **The host owns automatic-search identity.** A request is identified by the
   target owner/key, sorted unique validated item keys and category. Every item
   is reserved in the same transaction that creates its queued job. An exact
   active repeat joins the operation; any partial overlap fails as busy without
   retaining reservations for the non-overlapping items. Disjoint scopes may
   use a four-worker search lane. Generic jobs retain their one-worker lane.
2. **Jobs remain the lifecycle authority.** Search metadata records scope,
   phase, generation, deadline, cancellation intent and acquisition result
   beside one job row; it does not create a second lifecycle state machine.
   `cancelled` is a terminal job state. The native asynchronous API creates,
   reads, lists by target and cancels operations. Existing synchronous callers
   submit or join and wait for the same result.
3. **Cancellation is fenced at dispatch.** Queued, indexer and decision work
   can be cancelled immediately: the transaction increments the generation,
   writes the terminal state and releases only that operation's reservations.
   A late worker cannot overwrite it. A compare-and-set transition to
   `dispatching` is the boundary: before it, cancellation prevents a client
   add; after it, the client may already be acting and cancellation reports
   that the request is finishing. Search cancellation never calls the download
   client's remove operation.
4. **Deadlines and restart are truthful.** Queued work has five minutes to
   start and receives a fresh five-minute running deadline when a search worker
   begins it. Every external provider/client call is capped to the lesser of
   30 seconds and the operation's remaining time. Automatic work requires the
   selected indexer and download client to implement the additive deadline-aware
   plugin capabilities; the host rejects an adapter that cannot accept the
   remaining budget or whose per-call adapter state and arguments cannot be
   serialized before starting its I/O. Automatic calls run in an owned spawned
   process, so DNS, connection and TLS setup are inside the same terminate,
   kill and join bound. Plugins cannot depend on mutations made inside that
   child surviving in the host process; their durable state belongs in their
   external service. Built-in adapters additionally apply one
   monotonic budget across redirects, authentication, retries and response-body
   reads. Their existing manual and probe methods remain compatible. Runtime
   status and removal calls use the same process boundary so the monitor cannot
   retain the host indefinitely. Process transport cleanup has a separate
   bounded grace (up to 1.25 seconds for late-result drain, terminate/kill joins
   and reader join); it does not extend an operation's durable authority.
   These bounds are enforced with an independent watchdog and adapter-call
   isolation, so four stalled contract-compliant calls cannot permanently
   consume all four search workers and shutdown never waits without a bound. A
   Python future or thread cancellation is not treated as proof that synchronous
   I/O stopped. The isolation layer remains a last-resort fence for a plugin
   that violates its deadline contract; shutdown revokes late callbacks before
   storage or event resources close and makes no claim that Python killed the
   plugin thread. The monitor stops after its current bounded call instead of
   draining every remaining acquisition during shutdown. Before dispatch,
   timeout releases reservations and reports timeout. At or after
   dispatch it reports an uncertain result. Startup marks unfinished
   pre-dispatch work interrupted and dispatched work uncertain, atomically
   releases their reservations and never replays external calls. A late handle
   is retained as evidence without rewriting the terminal timeout or
   interruption.
   *Amended 2026-10-11:* a search asks its eligible indexers
   concurrently, as upstream `ReleaseSearchService.Dispatch` awaits every
   indexer together, so one search costs its slowest indexer's 30 s rather
   than their sum. Each automatic or feed call is a spawned interpreter, so
   one process-wide pool of eight slots caps indexer calls across every
   concurrent search and RSS pass (ADR-0057). An indexer's 30 s budget,
   shared by its queries and capped by the operation's remaining time, starts
   once it holds a slot; while it waits, the operation guard still ends the
   wait at cancellation or the deadline. (An indexer given a longer timeout has
   that long instead of 30 s:
   [ADR-0067](0067-out-of-process-plugin-execution.md), amended 2026-12-27.)
   Fan-out threads are private to the
   search, never the search job pool. Answers keep the indexers' configured
   order, so judging and its tie-breaks do not depend on who replied first.
   A cancellation or deadline seen by any indexer call ends the search at
   once: indexers not yet started are not asked, and calls already in flight
   finish within their own budget with their answers dropped. Provider
   backoff remains out of scope (ADR-0049).
5. **One durable row owns an active transfer.** Transfer identity is exactly
   `(download-client instance key, opaque handle)`. Resolve-or-create binds the
   identity transactionally with the acquisition. An exact target/item owner is
   reused; another scope is an ownership conflict. Imported, failed or removed
   rows release active ownership. The unavailable result of a status poll does
   not.
6. **Legacy duplicates require an explicit reconciliation.** Migration 0021
   adds nullable supersession metadata, operation tables and active-owner
   mappings without reconciling or rejecting existing duplicate rows. A
   repeatable dry-run/apply command groups exact active identities, selects the
   lowest compatible acquisition id, and marks later records as aliases while
   preserving their rows and append-only history. Inconsistent groups are
   reported and unchanged. Reconciliation performs no client or file calls.
   Aliases are omitted from live queue/read-model/monitor work; direct reads
   retain their supersession explanation and mutations return a stable conflict
   naming the canonical id.
7. **The browser recovers from the target, not local selection.** Detail and
   Wanted read bounded target operation status on mount, poll active work and
   refresh on focus. Until the authoritative read settles, automatic Search is
   unavailable. Active operations name their item scope, state that navigation
   does not cancel them, and expose a keyboard-reachable whole-operation Cancel
   action. Terminal no-result, failure, cancellation, timeout, interruption,
   reuse and uncertain dispatch remain distinct in the native API and in the
   view that watched the operation finish. A lost submission response is
   recovered by status rather than an automatic second submission.
   *Amended 2026-09-26:* the status panel reports work in
   progress, not history. It shows every active operation, and a terminal one
   only after this mounted view read it as active or first saw it after its
   baseline read; outcomes already terminal on arrival, reload or navigation
   are not shown. A watched outcome stays for Sonarr's command-message times
   (4 s success, 10 s for a person-triggered failure) or until dismissed. The
   overlap guard still uses every active operation, and each poll still
   requests bounded terminal records so a finish between polls reports its
   outcome. The presentation rule lives in DESIGN.md.

Native operation semantics take precedence where Sonarr/Radarr have no durable
equivalent. Compatibility adapters keep their existing upstream-shaped command
and error envelopes; this decision does not add native lifecycle vocabulary to
those surfaces.

## Consequences

- Navigation and reload cannot turn running host work into an idle browser
  control, and every automatic entry point shares one overlap guard.
- Cancellation can promise to prevent a download only before durable dispatch.
  Afterward the UI must say that the result is finishing or unknown.
- A repeated client handle cannot create a second live queue owner. External
  clients may still receive repeated add calls after a terminal or uncertain
  operation; the host records that truth rather than claiming distributed
  exactly-once delivery.
- Migration is safe with copied production data because it adds capability but
  performs no cleanup. Applying reconciliation to production remains a separate
  explicitly authorized action.

## Alternatives rejected

- Keeping progress only in React state leaves the host unable to arbitrate tabs,
  synchronous callers or restarts.
- Holding a database lock during indexer/client IO blocks unrelated work and
  still cannot cancel the external side effect safely.
- Treating every opaque handle as a torrent hash, or inferring identity from a
  title/URL, merges unrelated client transfers.
- Automatically deleting one duplicate loses history and can cancel or remove
  data the reconciliation did not create.
- Replaying unfinished operations after restart risks a second external add
  when the previous process died after dispatch.

## Amendment: typed outcomes (2026-11-07)

The operation's outcome is decided from typed results, never from message text.
Messages stay English for people and may be reworded freely.

- `reused` is `AutomaticResult.reused`, which the acquisition service sets when
  committing adopted the live acquisition that already owns the transfer. It
  describes this search, not the record, so it is not stored with it.
- `uncertain` is a `DispatchStatusUnknown` raised by a client add that outlived
  its deadline.
- `failed` rather than `no_result` for a search with no release is
  `SearchFailure.INDEXERS_UNAVAILABLE`. The acquisition stores its
  `search_failure` (`no_eligible_indexers`, `indexers_unavailable`,
  `nothing_accepted`, `no_candidates`) in a nullable column, because a caller
  waiting on an operation receives the stored record: the monitored sweep halts
  on `indexers_unavailable`, and compat bulk search defers the rest of its job on
  that or `no_eligible_indexers`, as it did when it matched their messages. A
  record whose search chose a release has none, whatever the client did next.
  Older rows have none; nothing is backfilled, since only a fresh search's record
  is ever classified by it. *Amended 2026-12-25:* a chosen release whose own
  download link failed stores `release_not_fetched`, so the sweep can tell it
  from a client that refused the add, which still stores none (ADR-0055
  decision 8). *Amended 2026-12-27:* it is stored only when the link of every
  release the search tried failed; the record's release is then the best of
  them. One dispatch covers all of a search's tries, so a cancellation after
  the first is still answered as finishing (decision 3), but it starts no
  further release, and neither does a search the host's shutdown waits for.

## Amendment: one phase table (2026-11-07)

Decision 2 keeps the job as the lifecycle authority; the phase beside it now has
one written table, `PHASE_TRANSITIONS` in `solarr.search_operations`:

| From | May move to |
| --- | --- |
| `queued` | `searching`, `cancelled`, `failed`, `timed_out`, `interrupted` |
| `searching` | `dispatching`, `finished`, `cancelled`, `failed`, `timed_out`, `interrupted` |
| `dispatching` | `finishing`, `finished`, `failed`, `uncertain` |
| `finishing` | `finishing`, `finished`, `failed`, `uncertain` |

Every other phase is final. Each guarded store update takes its source phases
from the table, and a move it lacks raises rather than being written. Phase and
outcome are enums (`SearchPhase`, `SearchOutcome`) on the native API, so the
generated client and the web UI name each outcome or fail their type check.

- **Only a dispatched search ends `uncertain`.** A search that raises a dispatch
  of unknown status before reaching `dispatching` ends `failed`. The service
  authorizes dispatch before calling the client, so this case was unreachable;
  the table now says so instead of the store accepting it.
- **Restart recovery is keyed on the phase.** It ends every search
  still in `queued`, `searching`, `dispatching` or `finishing`, whether or not
  the job service already ended its job, and frees its items. Stores that commit
  a job with their own rows end it through `storage.jobs.end_job`, which ends
  only an unfinished job, so the first ending written stands.
