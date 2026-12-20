# ADR-0021: minimal acquisition pipeline and the DownloadClient contract

- Status: accepted
- Date: 2026-08-21
- Scope: Phase 1C.3 — second plugin kind, acquisition seam, import/rename
  ownership, and the Docker tracer composition
- Builds on: ADRs 0014–0015, 0017–0018, 0020
- Amends: nothing; fills the design ADR-0020 deliberately left to this slice
- Amended by: [ADR-0061](0061-season-searches-and-packs.md) Decision 9: a
  multi-video transfer for several items imports each video for its own items

## Context

ADR-0020 makes 1C.3 the next slice: one stored movie and one stored episode
through search → decision → grab → import → rename in Docker, searching a
durable natively configured Torznab/Newznab instance and introducing the first
`DownloadClient` contract. ADR-0018 Decision 2 requires that contract to be
evidence-led and to cross the same discovery, manifest, validation, lifecycle,
and conformance paths as `Indexer`. What those decisions do not fix is the
contract's shape, how a release's transfer protocol is communicated, how a
second kind coexists in discovery and durable configuration, who owns file
naming, and what the controlled Docker composition looks like. Those are
decided here, before implementation, per the repository's seam-gets-an-ADR
rule.

Constraints inherited from earlier decisions:

- No media-kind branches in core (ADR-0015); naming and numbering belong to
  media-type modules (PLAN §4.2).
- Acquisition resolves indexer and download-client instances by contract and
  capabilities only — never by plugin ID, provisioning provenance, or media
  kind (ADR-0020 Decision 1).
- Plugins receive no privileged paths; built-ins cross entry-point discovery
  (ADR-0018 Decision 3). Contract values stay framework-free with zero runtime
  dependencies (Decision 2).

## Decision 1: `DownloadClient` is the second contract in `solarr-plugin-api`

New immutable values and one structural interface, alongside the existing
indexer module:

- `DownloadRequest(release: Release, category: str = "")` — what to fetch,
  plus an optional client-side label for locality in a shared client.
- `DownloadHandle(id: str)` — the client-native identity of one transfer
  (torrent info-hash, SABnzbd `nzo_id`, …). Opaque to the host.
- `DownloadState` (`StrEnum`): `QUEUED`, `DOWNLOADING`, `COMPLETED`, `FAILED`.
- `DownloadStatus(handle, state, message = "", files: tuple[str, ...] = ())` —
  `files` are the client's absolute paths of completed content and are
  meaningful only when `state is COMPLETED`.
- `DownloadClient` protocol: `probe() -> ProbeResult`,
  `add(request) -> DownloadHandle`, `status(handle) -> DownloadStatus`,
  `remove(handle, *, delete_data: bool) -> None`.
- `DownloadClientDefinition(manifest, factory)` mirroring `IndexerDefinition`.

Kind validation moves from `PluginManifest.__post_init__` (which hard-codes
`"indexer"` today) into the definition types: `IndexerDefinition` requires
`manifest.kind == "indexer"`, `DownloadClientDefinition` requires
`"download-client"`. The manifest itself only requires a non-blank kind. This
keeps the manifest kind-agnostic without letting a definition advertise the
wrong kind.

`Release` gains a required keyword-only field `protocol: str` (`"torrent"` or
`"usenet"` by convention; validated non-blank, not enum-fenced, so a future
kind does not force a contract release; read case-insensitively and kept
stripped and case-folded, since the host compares it by name —
ADR-0022 Decision 3). A download client's `PluginManifest.capabilities` are
case-folded the same way, so the protocol a client declares matches the
release's whatever its case. The indexer states what kind of
transfer its download URL initiates; nothing downstream can infer it from the
URL honestly. Torznab sets `"torrent"`, Newznab `"usenet"`. The supported
contract version stays 1: the package is unpublished and both in-repo
consumers change in this same slice, so a version bump would version-stamp a
contract nobody external ever saw.

Path semantics: `DownloadStatus.files` are paths in the download client's own
filesystem view. Phase 1C.3 requires the deployment to make those paths valid
for the Solarr host too (a shared volume mounted at the same path). Remote
path mapping is a real *arr feature and is deliberately deferred until a
deployment that needs it exists; the tracer documents the shared-mount
requirement instead of guessing a mapping model.

> **Amended 2026-12-02:** a finished transfer whose named videos the
> host cannot see, or whose import meets an `OSError` a later attempt can get
> past (a permission, a full disk; not a path too long), no longer fails. It stays `grabbed` with `import_failures` naming the
> file and the reason, as a pack that placed only some files already did, and every poll
> and *Try the import again* import it without another
> download. The reason names the folder and says whether it is missing on this
> host or only lacks the file. Failing it freed the items, and the same release
> was downloaded into the same unreadable folder. Upstream also keeps such a
> download in its queue with a warning. The health check reports it after an
> hour. Entries that failed before this change stay failed and offer Retry.

## Decision 2: one entry-point group per kind; durable instances carry a kind

ADR-0018's "one versioned package-metadata entry-point group" is realized as
one group **per contract kind**: `solarr.indexers` (existing) and
`solarr.download_clients` (new). A group is a discovery namespace for one
contract; mixing kinds in one group would make every consumer filter every
entry and turn a manifest typo into cross-kind noise.

`PluginRegistry` becomes generic over the adapter type with one shared
implementation of loading, quarantine, duplicate handling, normalization,
activation, and redaction. `PluginRegistry.discover_indexers()` and
`PluginRegistry.discover_download_clients()` are thin typed entry points over
the same code path, so both kinds cross identical validation by construction.

The `plugin_instances` table gains a `kind` column (migration
`0003_plugin_instance_kind`, backfilling `"indexer"` for existing rows).
`PluginInstanceStore` is scoped to one kind at construction: instance keys
remain unique across the table, but a download-client instance can never be
realized, listed, or removed through the indexer lifecycle or vice versa. A
`DownloadClientService` mirrors `IndexerService` over a shared generic
lifecycle base (same activation-before-persistence, same unavailable-instance
preservation, same redaction).

Capability lookup becomes real: services expose the enabled, running instances
whose manifest capabilities include a requested set. Acquisition uses only
that — it never names plugin IDs.

## Decision 3: the first download client is qBittorrent

qBittorrent over its Web API v2, stdlib-only transport like the Newznab
adapter, capabilities `{"probe", "download", "torrent"}`. Chosen over SABnzbd
because the controlled Docker composition is simpler on the torrent side: a
BEP-19 web-seeded torrent lets a stock qBittorrent complete a download from a
controlled HTTP server with no tracker, no peers, and no external network,
while a controlled usenet flow needs an NNTP server in the loop. SABnzbd
follows in Phase 1D per the Phase 1 exit criteria; this ADR adds no usenet
client.

Adapter behavior:

- configuration `url`, `username`, `password` (secret), `category` (optional),
  `timeout` (optional); only `http`/`https` URLs are accepted;
- `add` fetches the `.torrent` from `release.download_url` (bounded read),
  computes the v1 info-hash itself, and submits the file content — qBittorrent's
  add endpoint does not return an identity, and deriving the handle locally is
  what Sonarr/Radarr do;
- `status` maps qBittorrent states onto `DownloadState` and returns the
  client-side absolute file paths;
- transfers it did not add are out of scope (no orphan adoption policy yet).

## Decision 4: acquisition is a host module; media modules own naming

A new transport-independent `AcquisitionService` owns the pipeline. Its
per-acquisition state machine is `searching → grabbed → imported | failed`,
driven by the caller in two steps:

1. `start(target, item_keys, category)` — validate the items against the
   owning module, build the search query, search **every** enabled running
   indexer instance whose capabilities include `"search"`, decide, and grab.
2. `import_completed(id)` — poll the download client once; if the transfer is
   complete, import and rename; otherwise report the current state without
   side effects.

Native routes drive it: `POST /api/v1/acquisitions`,
`GET /api/v1/acquisitions[/{id}]`, and `POST /api/v1/acquisitions/{id}/import`.
The tracer (not a background thread) supplies the polling loop. Durable queue,
scheduler, retries, and history are explicitly **not** in this slice: they are
host responsibilities (ADR-0018 Decision 1) that Phase 1D must design with
evidence from this tracer, and an in-memory acquisition record is honest about
that instead of shipping a half-durable queue. Restarting the host forgets
in-flight acquisitions; the tracer records this limitation.

**Decision policy (minimal, evidence-first):** a candidate release is accepted
only if the unchanged `ClaimCoordinator`, scoped to the requested target,
returns a claim whose item set equals the requested item set exactly.
Candidates are ranked by seeders (then size) descending; the first accepted
release wins. Quality profiles, custom-format scoring, and upgrade comparison
are Phase 1D breadth — this policy exists to prove the loop, and every
rejection is recorded with its reason so the tracer output shows the decision
actually discriminating.

**Naming:** modules gain two operations consumed through a structural
`MediaNaming` protocol defined beside the acquisition service —
`search_query(items) -> str` and
`import_layout(items) -> PurePosixPath` (a relative,
extension-less destination; the host appends the source file's suffix and
sanitizes nothing itself — the module returns filesystem-safe segments).
`MovieModule` renders `Title (Year)[ - edition-key]`, `TvModule`
`Title/Season NN/Title - SnnEnn[-Enn]`. The claim-seam `MediaTypeModule`
protocol is untouched; core still never inspects media kind, and the
owner-branch AST gate keeps applying to the acquisition module.

**Import:** the host selects the largest video-extension file from the
completed transfer, hardlinks it into `library_root / import_layout(...)`
(copy fallback across filesystems), and reports the final absolute path. The
library root is explicit host configuration (`solarr serve --library-root`);
acquisitions fail with a clear error when it is absent. Imported files are
additive — no media-file table rows yet, because no schema consumer exists
until Phase 1D decides upgrade bookkeeping.

## Decision 5: the Docker tracer is a compose file in-repo

`docker/` gains a Dockerfile (workspace wheels installed into a slim Python
image), a compose file, and a controlled fixture service:

- **solarr** — `solarr serve` with a mounted database, library root, and the
  shared downloads volume;
- **qbittorrent** — stock upstream image, preseeded configuration with known
  credentials, downloads volume mounted at the same path as in the solarr
  container;
- **fixture** — one small stdlib HTTP server presenting a Torznab-shaped API
  that returns controlled releases, serves their `.torrent` files, and web-
  seeds the content bytes. Release names are chosen so the decision step must
  reject at least one candidate (wrong year/episode) per target.

The tracer script provisions one movie and one series over authenticated
native HTTP, configures the Torznab instance and the qBittorrent instance,
runs both acquisitions to completion, and asserts the imported files exist
under the module-rendered names. That transcript is the ADR-0020 gate
evidence.

## Amendment — 2026-11-28: how long rejections are kept

Recording every rejection kept them without bound: about 150 per acquisition,
133,370 rows at 875 acquisitions on one host, and `GET /api/v1/acquisitions`
read all of them on every call. Upstream keeps none past the search.

- An acquisition keeps its rejections while it is live and for 30 days after
  it imported or failed, the time of its last transition. An hourly task
  (`acquisition.rejections`) forgets older ones, 100 acquisitions per host
  write. One settled before transitions carried an instant counts as old.
  The record, its history and its files stay.
- `GET /api/v1/acquisitions` lists acquisitions without rejections
  (`AcquisitionRowResponse`). `GET /api/v1/acquisitions/{id}`, the queue and
  every write's answer keep them (`QueueRowResponse`). A client reading
  `rejections` from the list reads each acquisition instead.
- A failed download settled over 30 days ago no longer offers a search by
  hand from its refused releases; a retry still searches again.

## Rejected alternatives

1. **SABnzbd first.** Controlled usenet needs an NNTP server container and NZB
   authoring; the webseed torrent path exercises the same contract with fewer
   moving parts. SABnzbd lands in 1D where the second client also tests
   contract generality.
2. **Protocol inferred from the download URL.** `.torrent` and NZB URLs are
   indistinguishable strings; magnet detection is a special case that decays
   into sniffing. The indexer knows what it serves; making it say so is one
   field.
3. **A universal `Plugin` base or shared manifest subclassing.** Rejected by
   ADR-0018 already; the generic registry shares code, not contract shape.
4. **One mixed entry-point group for all kinds.** Every consumer would filter
   every entry and misdeclared kinds become cross-kind quarantine noise;
   per-kind groups keep discovery namespaced with identical machinery.
5. **Durable acquisition queue now.** A background scheduler, retry policy,
   and history schema designed without usage evidence is exactly the
   speculative infrastructure ADR-0017 warned about. The tracer produces that
   evidence first.
6. **Naming templates in core with per-kind format strings.** That is an
   `if is_tv:` wearing a template; PLAN §4.2 assigns naming to media modules.
7. **Remote path mapping.** No deployment in this repo needs it yet; the
   compose file mounts the downloads volume at one shared path instead.

## Acceptance gates

The ADR-0020 Phase 1C.3 gate applies verbatim. This ADR adds:

- `DownloadClientDefinition` and `IndexerDefinition` reject manifests of the
  wrong kind; `PluginManifest` accepts any non-blank kind.
- Torznab/Newznab set `Release.protocol`; the conformance suite asserts it.
- A fake in-repo download client and the real qBittorrent adapter (against a
  controlled Web API stub) pass one parametrized download-client conformance
  suite: probe, add, status-to-completion, files, remove.
- Indexer and download-client instances are invisible to each other's
  lifecycle services (kind-scoped stores over one table).
- An end-to-end in-process acquisition test (fake indexer + fake download
  client + tmp library root) proves search, rejection recording, grab, import,
  and module-rendered names for one movie edition and one episode without
  Docker.
- The existing claim, parser-import, and owner-branch architecture gates stay
  green over the new modules.
