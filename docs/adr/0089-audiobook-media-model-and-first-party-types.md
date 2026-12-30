# ADR-0089: audiobook media model and first-party media types

- Status: accepted
- Amended: 2026-12-29, a recording's production is derived (section 1)
- Amended by: [ADR-0096](0096-application-package-layout.md), which moves
  `media_types.py` into `library/`
- Date: 2026-12-27
- Scope: audiobook identity (`LibraryTarget` / `MediaItem`), edition matching policy,
  and first-party `MediaTypeRegistry` boundary
- Amends: [ADR-0018](0018-server-plugin-host-before-prowlarr-sync.md) Decision 2
  (states why media types remain first-party repository modules behind an internal
  registry rather than installable plugins)
- Builds on: [ADR-0015](0015-target-local-media-claims.md),
  [ADR-0016](0016-sqlite-library-record-adapters.md),
  [ADR-0024](0024-unsplit-movie-edition-claims.md)

## Context

Adding first-class audiobook management to Solarr introduces a third, non-video
media type into a codebase that previously only implemented `movie` and `tv`. That
surface exposes two architectural questions that must be settled before schema
and engine work rely on them:

1. **How audiobook identity maps to `LibraryTarget` and `MediaItem`.** Audiobook
   catalogs such as Audible describe specific recordings (with distinct
   narrators, casts, durations, abridgements, and release dates), not abstract
   literary works. Merging different recordings into one target or letting a
   catalog refresh overwrite another narrator's edition would lose monitoring,
   files, and search criteria.
2. **Whether a third media type should become an external plugin contract or stay
   first-party.** [ADR-0018](0018-server-plugin-host-before-prowlarr-sync.md)
   Decision 2 deferred that choice until a third persisted media type was added.
   Meanwhile, `api.py`, `cli.py`, and `LibraryStore` still had explicit `movie`
   and `tv` wiring ([ADR-0016](0016-sqlite-library-record-adapters.md) anticipated
   turning paired methods into an owner-keyed adapter registry when a third media
   type arrived).

## Decision

### 1. Recording-per-target identity with independently wanted edition slots

Audiobook identity reuses the target/item split from
[ADR-0015](0015-target-local-media-claims.md) and edition-slot model from
[ADR-0024](0024-unsplit-movie-edition-claims.md), without automatic work merging:

- **`LibraryTarget` (one added book recording):** holds a stable local key and
  book-level catalog attributes (title, author(s), series/collection, publication
  year). Each catalog add creates its own target; Solarr never automatically
  merges distinct recordings of the same literary work.
- **`MediaItem` (independently wanted audiobook edition):** adding a book creates
  one default edition item holding narrator, language, abridgement, runtime,
  release date, and catalog product identity (such as Audible ASIN plus
  marketplace region). Additional edition slots remain explicit user-managed
  additions, matching [ADR-0015](0015-target-local-media-claims.md) and
  [ADR-0024](0024-unsplit-movie-edition-claims.md). Two recordings of the same
  novel (for example, different narrators or GraphicAudio vs. single narrator)
  coexist as separate targets or explicit editions without refreshing either one
  overwriting the other's identity, files, monitoring, or search criteria.
- **`ItemFile` remains the logical per-item asset record for now:** multi-file
  audiobook directories and `item_file_parts` M:N ownership supersede
  [ADR-0081](0081-item-file-asset-ownership.md) in a dedicated follow-up ADR
  when multi-file asset lifecycle work lands; ADR-0081 remains active until then.

- **A recording's production is derived, not stored** ([#113](https://github.com/solarr-app/solarr/issues/113)).
  Whether it is a GraphicAudio production, a radio drama, dramatized or read by
  a full cast is read from the title, subtitle, publisher and narrators already
  held, with the same words that are read in a release name. One person credited
  alone, without such a word, makes a plain reading. Anything else is unknown: several
  narrators may read in turns or act. A stored field would need a migration, a
  refresh of every book to fill it, and a second place to correct; no catalog
  states the fact itself. A field a person can set stays possible, for a
  recording whose metadata says nothing.

### 2. Edition matching policy across search and import

Release titles on audiobook indexers frequently omit narrator, language, or
abridgement, even when those attributes are present in embedded file tags and
audio duration:

- When a release name **explicitly contradicts** the edition (for example,
  naming `Abridged` for an unabridged edition, or stating a different narrator
  or language), the audiobook module refuses it as a hard constraint so a higher
  bitrate never replaces an unabridged narration with an abridged one.
- When a release name **omits** narrator, language, or abridgement, it is
  accepted at search/decision time and verified at import time using embedded
  audio tags and total probed duration against the edition's metadata runtime
  before placement.

### 3. Media types stay first-party behind `MediaTypeRegistry`; integrations are plugins

Media types remain first-party in-repo modules behind an internal capability
registry (`MediaTypeRegistry` / `MediaTypeDescriptor` at top-level
`src/solarr/media_types.py`, avoiding circular imports with `solarr.media`),
while external-facing integrations—metadata providers (Audible catalog, Open
Library, etc.), indexers, notifiers, and media servers (Audiobookshelf,
Jellyfin)—remain plugins through `solarr-plugin-api`.

Concretely:

- `MediaTypeRegistry` (`src/solarr/media_types.py`) carries each owner's
  descriptor (presentation kind, quality domain, naming scheme,
  `feed_categories`, metadata kind, module builder, discovery binding, refresh,
  removal, and optional availability write), so `api.py`, `cli.py`, and other
  host composition code stop listing `movie` and `tv` by hand.
- `LibraryStore` moves from paired movie/TV read and write methods to an
  owner-keyed adapter registry behind the same SQLite/Alembic boundary
  ([ADR-0016](0016-sqlite-library-record-adapters.md)).

Amends [ADR-0018](0018-server-plugin-host-before-prowlarr-sync.md) Decision 2:
a third persisted media type stays first-party rather than introducing a
third-party `MediaTypeModule` plugin contract.

## Alternatives considered

1. **Externalize `MediaTypeModule` as a `solarr-plugin-api` plugin contract.**
   Rejected because:
   - Plugins own no SQLite tables or Alembic migrations
     ([architecture](../architecture.md)).
   - Core performs synchronous whole-library operations (`possible_targets`,
     `expand`, presentations) and owns crash-safe filesystem publication,
     deletion, and recovery.
   - Removing a media-type plugin would orphan persisted library targets,
     assets, and history.
2. **Automatic cross-recording work merging.** Grouping distinct Audible or
   community recordings under one canonical literary work would conflate
   incompatible narrations, abridgements, and runtimes, and risk refreshing one
   recording overwriting another's files or search criteria.
3. **One `MediaItem` per book without edition slots.** That would block adding a
   second edition explicitly and diverge from the uniform target→item model
   established in [ADR-0015](0015-target-local-media-claims.md).

## Consequences

- Core remains media-blind while gaining a single internal `MediaTypeRegistry`
  and owner-keyed `LibraryStore` adapter registry that scale cleanly to a third
  media type.
- Keeping opaque keys, narrow protocols, and an internal `MediaTypeRegistry`
  preserves the option to revisit external media types later without paying that
  complexity tax today.
- Metadata providers, indexers, notifiers, and media servers continue to evolve
  through `solarr-plugin-api` without privileging built-ins.
- Audiobook catalog refresh and edition monitoring remain isolated per added
  recording, and mismatched abridged/narrator releases are stopped before
  placement even when indexer titles are sparse.
