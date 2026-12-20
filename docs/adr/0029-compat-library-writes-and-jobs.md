# ADR-0029: translate compat library writes into host jobs

- Status: accepted for Phase 2.4 implementation
- Date: 2026-08-23
- Scope: metadata lookup, compat library writes, monitoring, commands, queue and history
- Builds on: ADRs 0018, 0021–0022, 0025–0026, 0028

## Context

The slice 2.0 capture proves two operations in Overseerr's movie-request path:
Radarr `GET /api/v3/movie/lookup?term=tmdb:<id>` and `POST /api/v3/movie`.
`PLAN.md` gives slice 2.4 a deliberately wider acceptance condition: add both
movies and series, change target/item monitoring, expose pollable `/command`
records and queue/history, and prove request → add → search → queue → import.

The existing host already owns the durable acquisition queue and append-only
history. `AcquisitionService.start` performs search, decision and grab
synchronously; completion/import is polled separately. A compatibility command
therefore cannot be another name for an acquisition: a command exists before a
search succeeds, may fail before an acquisition is created, and has the polling
shape the ecosystem knows, while an acquisition owns release selection,
transfer and import history.

Lookup also crosses the first metadata-provider boundary. Current Sonarr and
Radarr normally use project-operated proxy services, but those services are not
public contracts delegated to Solarr. The official TMDB and TVDB APIs require
application/project credentials and impose their own terms. A builtin that
copies an upstream application's credential, silently depends on its private
proxy, or claims production lookup without a user's credential is not viable.

Finally, `WriteCoordinator` serializes mutations but does not itself make calls
to several stores one database transaction: each store currently opens and
commits its own session. A compat add that commits the library row and then
fails to store its details/profile would be an upstream `POST` that partly
landed.

## Decision 1: metadata lookup is a credentialed, provider-neutral plugin seam

`solarr-plugin-api` gains the kind-specific `MetadataProvider` contract with
strict immutable, provider-neutral direct-identifier request and result values.
The first builtins use the official TMDB movie and TVDB series APIs with the
user's configured secrets. They are discovered and configured through the same
entry-point, manifest, normalized configuration, secret-redaction, durable
instance and lifecycle paths as other plugin kinds. Generic host code never
imports a concrete provider or selects one by plugin id; capability plus
external-id namespace selects a running instance.

Provider HTTP access stays outside database transactions. A 404 is a missing
result, malformed data is refused, and credentials or bearer tokens never enter
logs or persisted metadata. Tests and the Docker acceptance use a separate
fixture service and endpoint override with sentinel credentials; they never
depend on live metadata services or real secrets.

The provider result is also the normalized metadata record the host stores for
the target. Identification/catalog fields create the module-owned aggregate;
presentation fields remain host-owned metadata and let compatibility reads stop
answering the truthful empty values ADR-0026 required before a provider existed.
The storage format may preserve the typed result as JSON, but transports do not
store or replay an upstream response document.

## Decision 2: one application command owns an atomic library add

A transport-independent library command validates the complete provider result,
root folder, profile, target key, monitoring choices and item catalog before it
writes. The aggregate, target details, profile assignment, item monitoring,
compatibility projection and stored metadata commit as one SQLite transaction.
Compatibility transports call this command directly; they do not loop through
the native HTTP API and do not assemble the write out of independently
committing services.

Search begins only after that transaction commits. A failed lookup or invalid
write creates neither a target nor a command. A committed add remains a valid
library record even if its requested search later fails, matching the upstream
separation between adding a resource and running its search command.

## Decision 3: jobs and acquisitions are durable but distinct

The host gains a minimal generic job service, not a scheduler framework. A job
stores its kind and immutable request plus `queued`, `running`, `completed` or
`failed` state, timestamps, message and result. Submission commits the queued
record before a single host-owned worker executes side effects. Exceptions are
contained and recorded as failure. Shutdown drains or stops the worker
deliberately; jobs found queued/running after an unclean restart are marked
interrupted rather than replaying download side effects implicitly.

Phase 2.4 search jobs call `AcquisitionService.start` and record the acquisition
id in their result. The existing acquisition record remains the queue source,
and its append-only transitions remain the history source. The job table never
copies release, transfer or import state.

## Decision 4: implement the acceptance-driven unrecorded surface, no more

Besides the two recorded movie operations, slice 2.4 implements only the
unrecorded operations required to make its accepted workflow real:

- Sonarr `GET /series/lookup` and `POST /series`;
- `PUT /movie/{id}` and `PUT /series/{id}` for target monitoring;
- Sonarr `PUT /episode/monitor` for item monitoring;
- `POST /command` and `GET /command/{id}`;
- `GET /queue` and `GET /history` with the upstream pagination envelope.

> Amended 2026-10-11: `GET /queue` mirrors Sonarr 4.0.19 /
> Radarr 6.3 `QueueService` + `QueueController` (`src/solarr/compat/queue.py`).
> Rows are live (grabbed) acquisitions only — upstream's
> `DownloadMonitoringService.DownloadIsTrackable` drops imported, failed and
> ignored downloads — and only on the surface that projects their target (the
> controller's default `includeUnknown*Items=false`). Sonarr answers one row per
> episode; a multi-episode download's rows get stable derived ids in
> [2^30, 2^31) that `DELETE queue/{id}` and `queue/bulk` resolve back to the
> acquisition (an acquisition's own id wins a tie), while single-episode and
> movie rows keep the acquisition id. `status` is the client
> item's (`queued`/`downloading`/`completed`/`failed`), `trackedDownloadState`
> is `downloading`, `importPending` once complete, or `failedPending` with
> `trackedDownloadStatus` `error` for a client-reported failure. A downloading
> transfer the client reports stalled is `status` `warning` with the client's
> message as `errorMessage`, `trackedDownloadStatus` `ok`, state
> `downloading` and no status messages, as upstream's `stalledDL` row; a
> stalled queued transfer stays `queued` with the client's message as
> `errorMessage` (ADR-0064). `size`,
> `sizeleft`, `timeleft` and `estimatedCompletionTime` come from the plugin
> contract's `DownloadTelemetry`. Like upstream, which serves the queue from
> its tracked-download cache, answers are cached per transfer: fresh for 30 s,
> then served stale up to 5 min while one background read refreshes them; only
> a transfer with no usable answer is read inline, in parallel through the
> bounded boundary (4 s per read, 6 s for the page). Filters are upstream's
> (`seriesIds`/`movieIds`, `protocol`, `status`, `quality` by id, `languages`
> — which matches nothing, as no row states a language). Envelope defaults are
> upstream's: `pageSize` 10, sort key `timeleft`, a missing direction is
> `descending`, past-the-end pages clamp by integer division. Deliberate
> differences: a client that does not answer keeps its rows as
> `downloadClientUnavailable`/`warning` instead of vanishing (a slow answer
> inside the page deadline is not an outage); Solarr has no `paused`, delay or
> import-blocked state (an import refusal settles the acquisition `failed`), no
> pending releases, and no language detection (`languages` stays empty).

Their key sets and enum spellings are pinned from the captured-version OpenAPI
documents and focused fixtures. Collection command reads, queue/history
mutations, editor/bulk resources, and unrelated command names wait for traffic
or a later acceptance condition that exercises them.

The captured Radarr lookup and add must replay without remaining in `PENDING`.
For response facts that necessarily differ by host (allocated id, path, time),
the harness permits one narrow declared tolerance per measured field and fails
when it becomes unused.

## Decision 5: the live gate uses deterministic metadata and real acquisition

The Docker verifier drives stock Overseerr through its request endpoint. A local
metadata fixture resolves the requested id; ordinary native configuration adds
the provider, indexer, download client, root and profile. The resulting target
must appear through the compat read, its command must be pollable, its
acquisition must traverse the durable queue/history, and the imported renamed
file must exist. A `201` response or an empty queue alone is not acceptance.

## Rejected alternatives

1. **Use Sonarr/Radarr's proxy services or copied application credentials.**
   Those are project-operated implementation details, not Solarr's licensed
   public provider contract.
2. **Call TMDB/TVDB without durable plugin configuration.** It would privilege
   builtins and make secrets an environment-only second lifecycle.
3. **Treat an acquisition as a command.** It cannot represent lookup/write
   failure or a queued command before an acquisition exists, and it would mix
   workflow polling with transfer history.
4. **Run acquisition inline in `POST /movie` or `POST /series`.** A slow or
   failed indexer/download client would turn a valid add into a failed or timed
   out write and could start external side effects before the target commits.
5. **Rely on `WriteCoordinator` alone for atomicity.** A reentrant process lock
   serializes calls but cannot roll back transactions already committed by
   separate stores.
6. **Implement the whole pinned command/queue/history OpenAPI.** The slice has
   no traffic or acceptance evidence for those additional verbs and resources.
