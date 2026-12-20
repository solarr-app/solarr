# ADR-0016: persist module-owned library records behind the claim seam

- Status: accepted and implemented
- Date: 2026-08-20
- Scope: Phase 1B SQLite schema, migrations, record adapters, and tracer
- Builds on: ADRs 0014–0015

## Context

Phase 1A proved that core can coordinate opaque `LibraryTarget`, `MediaItem`,
and `MediaClaim` values while movie and TV modules own matching. Its modules
were intentionally constructed from immutable in-memory records. Phase 1B must
make those records durable without replacing the proven interface with a
storage-aware protocol or putting movie/TV columns onto common core values.

The phase also needs migration evidence from an empty database. Calling
SQLAlchemy `create_all()` would create current tables, but would not establish
the versioned upgrade path required by PLAN.md.

## Decision

SQLite is the Phase 1B runtime database and Alembic owns every schema change.
The executable migration runner upgrades a supplied database to `head`; runtime
code never calls `create_all()`.

Two shared tables persist only opaque identity and stable ordering:

- `library_targets(owner, target_key)`; and
- `media_items(target_id, item_key, position)`.

Owner-specific tables persist the facts used by the existing modules:

- movie targets, title aliases, editions, and edition aliases; and
- TV targets, season-scoped title aliases, episodes, and absolute/special-
  absolute locators.

Canonical standard and dated episode locators remain columns on an episode.
Repeated absolute locators are rows. Locator numbers are stored as text so a
fractional special-absolute value is not truncated or changed by a database
numeric conversion; adapters rehydrate the Phase 1A int/float boundary.

`LibraryStore` holds paired write and read methods per media type rather than a
persistence hook on the Phase 1A module interface, which would import SQLAlchemy
and Alembic into modules PLAN.md §4.3 keeps pure. Storage is therefore a second
layer below the claim seam that knows movie from TV. The owner-branch gate in
`tests/test_architecture.py` does not catch this, because the knowledge is
structural rather than a comparison against an owner literal. Two media types
and one store make the paired methods the honest shape; a third media type turns
them into an adapter registry keyed by owner.

`LibraryStore` validates a complete `MovieRecord` or `TvRecord` with the owner
module before inserting it. Reads reconstruct those same immutable records and
then instantiate the unchanged `MovieModule` and `TvModule`. SQLAlchemy rows do
not cross the media-module seam, and `ClaimCoordinator` does not know that the
records came from SQLite.

The Phase 1B tracer is deliberately an artifact, not the general Solarr CLI. It
migrates a new database, writes one multi-edition movie and one episodic series,
reloads both modules, resolves one representative release for each, and emits
stable JSON claim summaries. Broader CRUD, update/delete behavior, monitoring,
and the native API/CLI remain Phase 1D work.

## Rejected alternatives

1. **One wide media table with nullable movie and episode columns.** This would
   recreate invalid mixed-media states below the interface that Phase 1A
   deliberately made opaque.
2. **Let modules query a generic repository during each protocol call.** That
   would change the proven pure seam and make a single resolution depend on
   several implicit transactions. Phase 1B instead treats SQLite as the durable
   source from which validated immutable module snapshots are built.
3. **Store serialized record blobs.** Blobs make the tracer easy but abandon
   relational constraints and make future migrations, lookup indexes, and
   Sonarr/Radarr importers needlessly opaque.
4. **Use metadata `create_all()` as the empty-database path.** It provides no
   exercised migration history and conflicts with the Phase 1 storage rule.

## Consequences and acceptance gates

- The Phase 1A protocol and coordinator stay unchanged.
- The initial migration contains the full target, item, title, alias, edition,
  episode, and locator schema needed by the tracer.
- A migration test upgrades an empty database, verifies its Alembic revision, and
  asserts `compare_metadata` finds no difference between the migrated database
  and `Base.metadata`, so the migration and the runtime ORM cannot drift apart;
  running the upgrade again is harmless.
- PLAN.md §4.6 requires WAL journaling and single-writer discipline via a write
  queue. Phase 1B implements neither: it enables `PRAGMA foreign_keys` per pooled
  connection and leaves journaling at the SQLite default. The engine factory in
  `storage/database.py` is where both land, once a concurrent writer exists.
- Module loads read a whole owner's library and rebuild the module on every call.
  Query count is constant per load, but the size is not bounded, and the shape
  that must change for the PLAN.md §6 large-library risk is the module interface
  taking a full record tuple — not the SQL.
- A round-trip test proves persisted records still resolve representative movie
  and episode releases through `ClaimCoordinator`.
- The executable tracer creates its database and prints the expected two claim
  summaries.
- Phase 1B does not authorize acquisition adapters or Phase 1C policy.
