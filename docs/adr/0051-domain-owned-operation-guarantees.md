# ADR-0051: operation guarantees are explicit and recovery stays domain-owned

- Status: accepted (design; manual-import application not implemented)
- Date: 2026-09-26
- Scope: native operation contracts and a bounded manual-import application plan
- Builds on: [ADR-0029](0029-compat-library-writes-and-jobs.md),
  [ADR-0035](0035-manual-acquisition-and-recovery.md),
  [ADR-0040](0040-completed-download-monitor.md),
  [ADR-0044](0044-durable-search-operations-and-transfer-ownership.md),
  [ADR-0047](0047-reviewed-import-of-existing-files.md)

## Problem and decision

A caller needs to know whether losing a response lost the work, whether retry
can repeat an effect, and what cancellation or restart means. Search jobs,
acquisitions and reviewed filesystem imports already have different recovery
rules. Hiding those differences behind a generic job status would overstate
their guarantees.

Use a shared vocabulary and an explicit capability matrix, with each domain
owning its identity, durable evidence and recovery. A job describes execution;
it is not proof that an external effect happened or can safely be replayed.
There is no universal operation table, callable replay engine, distributed
exactly-once promise, or new plugin execution contract in this decision.

This ADR changes no running code. The current matrix describes inspected
behavior; the proposed matrix and manual-import plan are requirements for future
implementation. Existing ADRs remain authoritative for current behavior.

## Vocabulary and boundaries

- **Operation identity** names one accepted attempt; **scope** names the work
  it may affect. An exact active repeat may join; a retry after a terminal
  result can be a new attempt. Neither implies an external service deduplicates.
- **Dispatch** is the domain's irreversible-effect boundary. For search it is
  authorization to call the download client, not proof the client accepted.
  For filesystem import, staging bytes and publishing/recording them are
  separate boundaries.
- **Cancellation requested** is intent. **Cancelled** promises no further
  authorized work, but does not undo effects already committed. A domain must
  say when it is finishing an indivisible step instead.
- **Resume** continues explicitly persisted work. **Reconcile** inspects
  authoritative effects before deciding what remains. **Interrupted** means
  execution stopped without a promise to continue. **Uncertain** means the
  available evidence cannot establish an effect's outcome.
- **Result retention** is separate from a mounted UI message's lifetime and
  from the lifetime of the queue entry or target. Absence from a bounded list
  is not evidence that an operation never existed.

## Current guarantees (inspected at `cfc1a8b`)

| Dimension | Automatic search | Acquisition and completed-download import | Reviewed manual import |
| --- | --- | --- | --- |
| Identity and scope | Search ID plus one job; target, sorted unique item keys and category; atomic item reservations | Acquisition ID; active transfer owned by client-instance key plus opaque handle, with target/item ownership | No durable operation ID; request names folder, relative source paths and reviewed target/items |
| Repeat / join / retry | Exact active scope joins; partial overlap conflicts; terminal repeat is a new attempt | Active handle reused only for compatible ownership; retry starts search for a new attempt; imported acquisition import is a no-op | In-process serialization; repeated effects are checked from files/records, returning `already_imported`; no retained response to join |
| Dispatch / effect boundary | Durable compare-and-set to `dispatching` precedes external add | Client add precedes handle persistence; placement precedes all item records and final acquisition transition | Staging, no-clobber publication, then item records; a batch is not an atomic filesystem transaction |
| Cancellation | Before dispatch prevents add and fences late workers; after dispatch reports finishing; never removes a transfer | Explicit removal is separate: can notify client, optionally delete data, and forget row even when client notification fails; import has no cancellation API | Unsupported; response loss or navigation does not prove the synchronous worker stopped |
| Restart | Pre-dispatch work interrupted; dispatched work uncertain; reservations released; no automatic external replay | Monitor reconciles retained `grabbed` rows immediately and periodically; import rechecks present effects; a lost unrecorded handle cannot be reconstructed by the monitor | No automatic resume or result recovery; explicit repeat/rescan can adopt identical placed bytes and complete missing records |
| Deadline / progress | Five-minute queue and running budgets; bounded adapter calls; durable phase and outcome | Adapter status/removal calls bounded; filesystem copy has no operation-wide elapsed-time guarantee | Synchronous copy has no elapsed-time bound, progress record or proxy-timeout immunity guarantee |
| Retained outcomes | Job/search rows persist without a configured age purge; target list returns all active plus bounded terminal rows; direct ID read remains available | Append-only acquisition history survives queue removal; imported records/files remain separate evidence; target lookup may become null | Per-file results exist only in response; item file records retain effects, not request failures or a batch outcome |

The acquisition row deduplicates active transfer ownership **after a handle is
known**; it does not promise one external add. Search expiry can have
`outcome=timeout` with `phase=uncertain`; restart after dispatch uses
`outcome=uncertain`. Do not collapse these into success or safe-to-repeat.
Generic jobs mark unfinished jobs failed/interrupted on startup and do not
replay callables. Their normal shutdown waits for generic work; they are not a
universal finite-I/O guarantee.

Sources: [search coordinator](../../src/solarr/search_operations.py),
[search persistence](../../src/solarr/storage/search_operations.py),
[jobs](../../src/solarr/jobs.py),
[acquisition service](../../src/solarr/acquisition.py),
[acquisition persistence](../../src/solarr/storage/acquisitions.py), and
[review import](../../src/solarr/manual_import.py).

## Proposed guarantees

| Domain | Preserve | Selected addition / unsupported guarantee |
| --- | --- | --- |
| Automatic search | ADR-0044 identity, reservations, generation fences, phase-sensitive restart and retained evidence | No lifecycle implementation change. Continue explicit uncertain-dispatch guidance; do not auto-resubmit a lost response. No exactly-once add guarantee. |
| Acquisition/import | Transfer identity and acquisition history; ADR-0040 monitor reconciliation; explicit removal semantics and upgrade checks | No second lifecycle or generic cancellation. Future presentation can describe reconciliation, but must not claim a client was cancelled merely because a queue row vanished. |
| Reviewed manual import | ADR-0047 review, path validation, no source modification, no overwrite, per-file outcomes and idempotent effects | Durable accepted attempt, repeat/join identity, status independent of HTTP lifetime, retained per-file results/History, cancellation between safe steps, restart reconciliation with explicit retry for unfinished copies. Automatic restart of arbitrary copies remains unsupported. |

For manual import, persist accepted attempts and terminal results until
an explicit domain retention policy replaces this default; there is no silent
age expiry in the first application. These results outlive UI dismissal and
target removal and retain
opaque identifiers plus an explanatory snapshot, without inventing a current
target. A future purge must specify response-loss recovery and deduplication
behavior; UI dismissal is never a purge. Avoid storing credentials or file
contents in result documents. This snapshot guarantee is new for manual import;
it does not describe current acquisition history. Current acquisition history
retains ID/state/message after queue removal but loses the joined target,
title and items. Improving that projection would require a separate selected
slice and migration; this decision does not promise it for existing acquisitions.

Native contracts may add explicit capability/outcome fields. Compatibility
adapters preserve their qualified upstream response shapes. In particular,
Manual import does not add a Sonarr/Radarr `manualimport` route or pass native states
through existing compatibility command envelopes.

## Manual-import application plan (not implemented)

One vertical slice: a reviewed selection continues after browser/proxy response
loss, can be found after reload, and records per-file results in History.
Manual import remains deferred; this design does not
promote it, task controls, or cross-page diagnosis.

1. **Accept an immutable manifest.** Keep scan and preview unchanged. A new
   submission persists an import-domain manifest and its job atomically before
   scheduling. Use an opaque operation ID and client-generated submission key.
   Persist a unique submission-key-to-operation-and-manifest-digest mapping,
   atomically on creation and on every join, so every accepted key remains
   recoverable after response loss or restart. Bind the digest to the normalized
   folder, ordered selections, sorted item keys
   and reviewed destinations; a same-key/same-manifest repeat returns the same
   operation even when terminal, while a different manifest conflicts. Different
   keys with the same active manifest join; overlapping source, target/item or
   destination claims conflict. Admission and later validation must share the
   existing library/import coordination; reservations do not replace path,
   ownership, removal or upgrade guards. Freeze destinations so naming changes
   do not silently redirect accepted work. Record source stat identity for
   change detection and revalidate at execution; stat identity is not proof of
   unchanged content. Changed source, target, root or unsafe path requires review.
2. **Execute through the import domain.** One serialized import lane initially;
   no new scheduler framework. Preserve existing media-owned layout and quality
   policy. Track queued/running/terminal job state with domain phase, file
   counts, per-file outcome, destination and reason. Partial success is an
   explicit domain outcome, not an all-or-nothing promise. Report byte progress
   only if measured. HTTP disconnection does not cancel accepted work.
3. **Fence cancellation and restart.** Queued cancellation prevents placement.
   Persist or deterministically derive each entry's operation/file-effect-owned
   staged path before creating it; recovery and cancellation may remove only
   that entry's stage. Replace the current destination-wildcard stale-stage
   sweep for this path; another operation's retained stage is not disposable.
   A copying worker checks cancellation between chunks. Once publication begins,
   finish that file's publication/record
   reconciliation before honoring cancellation for remaining files; expose
   `finishing` during that boundary. Already imported files and source files
   remain untouched. Fence generations so a late worker cannot overwrite a
   terminal result. On restart, the import domain reconciles manifest entries
   against staged paths, destination bytes and records: retain known successes,
   complete verifiable publication/record gaps, and mark unstarted or unfinished
   copies interrupted. Conflicting or unverifiable effects need review. Do not
   automatically replay unfinished copies or claim a vanished temporary file
   proves failure. Shutdown must stop admission, request cooperative stopping,
   and fence callbacks before storage closes; stalled filesystem I/O cannot be
   declared killed by cancelling a Python future. The first manual-import application
   explicitly has **no finite shutdown bound for stalled filesystem I/O**:
   shutdown keeps storage open and waits for the import worker to reach a safe
   boundary and exit. Only then does it close storage. An operator/process kill
   uses the restart reconciliation path. A finite shutdown guarantee would
   require a separately reviewed I/O isolation design, not a background thread
   allowed to resume against closed storage.
4. **Retain outcomes and retry deliberately.** A retry of unresolved entries
   creates a linked attempt after revalidation; it never overwrites the original
   results. Proven successful entries do not produce a second import event.
   Persist the per-file outcome and its History event with the relevant record
   writes transactionally where possible; otherwise recovery must finish the
   gap using a unique operation/file/effect key. History projects import-domain
   facts alongside acquisition facts, with explicit origin and correlation;
   do not fabricate an acquisition/transfer for an existing local file. Preserve
   filtering-before-pagination, totals and readable removed-target snapshots.
5. **Expose additive native status and client recovery.** Plan authenticated
   `/api/v1/manual-import-operations` submission/listing, direct ID status, and
   explicit cancel/retry actions. Submission returns accepted ID/status promptly;
   lookup by submission key recovers a response lost before the ID arrived.
   Status exposes supported actions, phase, counts and retained per-file results;
   listing/results have explicit bounds. The existing synchronous import endpoint
   remains a backward-compatible native wrapper over the same capability and preserves its
   result shape. The UI remembers the submission key, recovers by read after
   transport failure, and never automatically creates a fresh attempt. Reload
   lists host-owned active/recent work; History owns retained outcomes. Keep
   transient search messaging unchanged. Generate client contracts from
   the native schema; choose exact request/status fields in the manual-import ADR
   amendment before implementation depends on them.
6. **Prove and deliver.** Add a migration qualified on copied data; exercise the
   scenario cases below with fault injection, then native/client contract tests
   and desktop/phone/keyboard import journeys. Stop at durable reviewed import;
   no move/replace mode, automatic destructive cleanup, universal operations UI,
   new dependencies or plugin worker platform.

## Scenario traces and verification map

These are design traces, not claims that unimplemented manual-import tests pass.
Existing test names below are inspectable anchors; fresh executed evidence and
independent review were recorded with its delivery.

| Scenario | Existing behavior / test evidence | Manual-import required proof (missing today) |
| --- | --- | --- |
| Submission response lost | Search UI reads status without a second POST: `actions.test.tsx`, “a lost submission response recovers the operation without a second POST”; manual import only has effect-based retry | Commit admission, drop HTTP response, recover by submission key before/after completion; one operation and one effect/event |
| Navigation/reload | Search active work read from host, terminal notices transient (ADR-0044); no manual-import result recovery | Navigate during cross-filesystem copy and reload into durable progress/results; a disconnected client cannot abort the accepted worker |
| Concurrent duplicate or overlap | `test_exact_scope_joins_and_partial_overlap_reserves_nothing`; `test_simultaneous_identical_reservations_create_exactly_one_operation`; active transfer ownership tests | Same-key and different-key exact repeats join; both keys resolve after completion/restart and either key with a changed manifest conflicts; mismatched key/overlapping entries conflict atomically; failed admission leaks no reservations |
| Partial completion | `test_collisions_never_overwrite_and_a_partial_retry_completes`; current response distinguishes failed/imported/already-imported | Crash between batch files and between item record/result/history writes; preserve successes, report partial outcome, deduplicate recovery History |
| Restart before dispatch/publication | `test_restart_distinguishes_pre_dispatch_from_uncertain_dispatch`; `test_startup_marks_queued_and_running_jobs_interrupted_without_replay` | Restart with accepted manifest, no worker, and half-copied stage; no publication without reconciliation/explicit retry |
| Restart after dispatch/publication | Same search restart test; `test_a_second_host_over_the_same_database_resumes_a_grabbed_transfer`; `test_bytes_placed_before_an_interruption_are_adopted_after_restart` | Kill process after publication before first/last item record and before terminal result; reconcile identical bytes, retain truthful uncertainty on conflicts |
| Cancellation boundary / late result | `test_dispatch_winner_cannot_be_overwritten_by_a_stale_cancel_read`; `test_expiry_fences_old_work_without_releasing_a_new_retry`; `test_shutdown_fences_late_adapter_callbacks_before_storage_closes` | Cancel queued, mid-copy, immediately before/after publication; delayed worker cannot change cancelled state or release a new attempt's claims; a different operation's retained stage survives cancellation/restart cleanup |
| Blocked-copy shutdown | Generic jobs wait for work (`test_shutdown_waits_for_work_and_rejects_new_submissions`); no finite filesystem-I/O bound today | Hold a copy read/write blocked, request shutdown, verify no premature shutdown/storage close; release I/O, observe cooperative stop and drain, then close; separately kill the process and verify restart reconciliation |
| Retention / removal | `test_removing_a_queue_entry_cancels_its_transfer_and_keeps_its_history`; search store direct read vs bounded terminal listing | Read result after reload/restart/target removal; listing beyond its first page; no event duplication on already-imported retry; explicit retention boundary tests |

Test homes: [search store](../../tests/test_search_operations.py),
[search concurrency/recovery](../../tests/test_search_operation_recovery.py),
[jobs](../../tests/test_jobs.py), [acquisition](../../tests/test_acquisition.py),
[manual import](../../tests/test_manual_import.py),
[browser action units](../../frontend/src/features/actions.test.tsx).
Existing restart tests often construct the persisted boundary state; they are
not physical power-loss tests. Manual import needs controlled subprocess termination
at its new boundaries and a real cross-filesystem copy, in addition to unit
fault injection. Neither proves survival of filesystem or hardware corruption.

## Alternatives and consequences

A universal job table owning every domain would duplicate acquisitions and
blur filesystem reconciliation. Automatically replaying arbitrary callables
could issue another download add or overwrite the evidence needed to recover.
Treating request cancellation as rollback would misstate already published
files. Retaining only transient UI results loses the user's recovery path.

The chosen contract makes unsupported guarantees visible and lets native
clients recover without guessing. Manual import will add domain persistence and
retention cost, but it does not require migrating search or transfer state.
All current compatibility behavior and source-preservation boundaries remain.
