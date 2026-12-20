# ADR-0025: surface-scoped compat resource id projection

- Status: accepted
- Date: 2026-08-22
- Scope: how Sonarr/Radarr-shaped integer resource ids map onto native library
  targets, media items, item files, and configuration records
- Builds on: ADRs 0015 (target-local claims), 0016 (library records), 0018
  (compat surfaces are inbound transports), 0022 (importer translation)
- Required by: PLAN §5 Phase 2 slice 2.0; blocks every mapper in 2.3–2.5

## Context

Every ecosystem tool addresses upstream resources by integer id. The slice 2.0
capture (`docs/compat-scope-capture.md`) shows what that means concretely:
Bazarr enumerates `GET /api/v3/series/` and then stores the `id` it saw as the
series' identity for the life of its own database; Recyclarr writes
`PUT /api/v3/qualityprofile/1`; Overseerr stores the Sonarr and Radarr ids of
everything it has requested and re-reads them later to decide availability. A
tool that gets a different id for the same thing after a restart does not error
— it silently treats it as a different thing, or loses track of it entirely.

Solarr's native model has no such ids to hand out. `library_targets` and
`media_items` do have integer primary keys, but they are an internal detail of
one database: the Phase 1D importers key records by `target_key`, a re-import
can renumber them, and a target's identity is its key, not its row number.
Nothing in the native model corresponds to `episodeFile` or `movieFile` ids
either, and the two compat surfaces number their resources independently — a
Sonarr series 1 and a Radarr movie 1 are unrelated resources that happen to
share an integer.

There is a precedent to follow rather than invent around. Phase 1C.2c's
`compat_indexer_resources` table already maps `(surface, remote_id)` onto a
durable `instance_key`, precisely because Prowlarr caches the remote ids it was
given. This ADR generalizes that pattern instead of adding a second mechanism.

## Decision

### 1. The projection is durable and explicit, never derived

A compat id is a stored fact, allocated once and kept, not a function of a
native row id, hash, or key. `compat_resource_ids` holds
`(surface, resource, remote_id, native_key)` with `(surface, resource,
remote_id)` unique and `(surface, resource, native_key)` unique.

Rejected: exposing `library_targets.id` directly. It ties a public identifier
to an internal sequence, so a re-import, a merge, or any future maintenance
rewrite silently rebinds ids that live in other tools' databases.

Rejected: deriving an id by hashing the native key. Collisions become
data-corruption bugs in someone else's database, and 32-bit id space makes them
likely enough to matter.

### 2. Namespaced per surface and per resource

`surface` is `sonarr` or `radarr`; `resource` is the upstream resource name as
the tool spells it (`series`, `episode`, `episodeFile`, `movie`, `movieFile`,
`qualityprofile`, `customformat`, `tag`, `rootfolder`, `qualitydefinition`).
Ids are allocated per `(surface, resource)` pair and are unrelated across pairs,
which is exactly the upstream behaviour the capture recorded.

Configuration resources are surface-scoped too, even though the native records
behind them are shared. Sonarr and Radarr number their own quality profiles, and
a Recyclarr config addressing `qualityprofile/1` on both surfaces must be able
to mean two different native profiles or the same one, depending on what the
projection says — not on an accident of shared numbering.

### 3. What each upstream resource points at

| Upstream resource | Native record |
|---|---|
| `series` | a `LibraryTarget` owned by the TV module |
| `episode` | a `MediaItem` under such a target |
| `episodeFile` | an item file row for such an item |
| `movie` | a `LibraryTarget` owned by the movie module |
| `movieFile` | an item file row for an item under such a target |
| `qualityprofile`, `customformat`, `tag`, `rootfolder`, `qualitydefinition` | the corresponding native configuration record |

`movie` projects onto the **target**, not the item. ADR-0015 lets a movie work
expand to several edition items; upstream Radarr has no concept for that, and
the capture shows Overseerr adding, monitoring, and polling a work. Editions stay
invisible to the compat surfaces, which is a translation loss the native API does
not have — the same trade the custom-format importer already makes (ADR-0022
Decision 1).

### 4. Allocation happens on the write path

Ids are allocated when a native record is created — by the native API, the CLI,
an importer, or a compat write — through the existing write-coordination seam.
A compat read never allocates: a `GET` that had to write would put a mutation
behind every list call, break the read path on a read-only lease, and make two
concurrent readers race for the same id.

A migration backfills the projection for records that predate the table, in a
deterministic order (native key, ascending), so the first exposure of an existing
library is reproducible rather than dependent on which tool asked first.

### 5. Retirement, not reuse

Deleting a native record retires its projection row: the id is marked retired
and never reassigned. A tool that asks for a retired id gets upstream's
not-found answer, which is what it does when a series is deleted upstream too.
Reusing the integer would silently rebind a stale reference in another tool's
database to an unrelated record — the one failure mode this whole ADR exists to
prevent.

Re-import is not deletion. An importer that re-encounters the same
`target_key` reuses that key's existing projection, so the Sonarr ids Bazarr
cached survive a re-import of the same library.

### 6. A record with no projection on a surface is simply absent

A TV target has no `radarr:movie` projection and never gains one. On the Radarr
surface it does not appear in `GET /api/v3/movie` and it is not an error — it is
not a movie. A request for an id with no projection on the addressed surface
answers with upstream's not-found shape for that surface, never with a native
error body and never by falling back to the other surface's projection.

## Consequences

- The mappers in slices 2.3–2.5 translate ids through one seam and never touch
  native row ids. A mapper that needs to invent an id is a sign the projection is
  missing an entry, not a licence to compute one.
- `compat_indexer_resources` remains as it is for now: it predates this table and
  carries a `document_json` payload this one does not. Folding it in is a
  follow-up, not a Phase 2 prerequisite; the two must not diverge in semantics.
- The native API keeps exposing native keys. Compat ids are a compatibility
  artifact and do not leak into `/api/v1`.
- Editions are unaddressable through the compat surfaces. If that turns out to
  block a real tool, the answer is a documented projection of edition items onto
  distinct `movie` ids — a new decision, recorded then, not a quiet change here.

## Alternatives considered

**Per-surface derived offsets** (e.g. Radarr movie id = target id + 1_000_000).
Cheap, and wrong for the same reason as §1: it is still a function of an internal
sequence, and the offset becomes a permanent public constant.

**One shared id space across both surfaces.** Simpler table, but it contradicts
the captured behaviour: both applications hand out small integers starting at 1,
and tools that talk to both would see suspiciously sparse ids. Compatibility is
the point of these surfaces.

**Allocating lazily on read.** Tempting because it defers work to first use, and
rejected in §4: it makes reads writers.
