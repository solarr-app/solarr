# ADR-0042: native tag identity and compatibility projection

- Status: accepted
- Date: 2026-09-25
- Scope: native tag identity, target assignments, and Sonarr/Radarr tag projection
- Builds on: ADRs 0016 (SQLite library records), 0018 (compatibility is a
  transport), 0025 (surface-scoped IDs), and 0026 (compatibility library reads)

## Context

Solarr has compatibility tags, but no native tag model. `compat_tags` currently
stores one inert resource per `(surface, remote_id)`, makes labels unique only
within that surface, and allocates IDs independently with `max + 1`. The route
trims leading and trailing whitespace, rejects a blank label, and otherwise
preserves case and internal whitespace. Only collection `GET` and `POST` are
mounted. Compatibility library projections always answer `tags: []`, and the
library write path currently ignores a submitted `tags` member.

Those details are already observable. A Seerr-oriented regression proves that a
tag created on Sonarr remains Sonarr-only and survives restart. Recorded Bazarr
and Overseerr traffic proves collection reads on both surfaces. The pinned
OpenAPI documents describe item `GET`/`PUT`/`DELETE`, but this repository has no
captured runtime evidence for those operations or for non-empty library tag
assignments. This decision therefore preserves the implemented collection
behavior and requires focused evidence before adding more compatibility verbs;
it does not claim unverified upstream behavior.

Native organization needs a different shape. A tag must be assignable to either
kind of `LibraryTarget`, survive rename and restart, filter before pagination,
and later scope indexers. At the same time, upgrading must not merge a Sonarr tag
and a Radarr tag merely because both happen to be `{id: 1, label: "request"}`.

## Decision

### 1. A tag has a native immutable ID; its label is mutable data

`native_tags` owns an integer `id`, a display `label`, and a `label_key`. Foreign
keys and API writes use `id`; labels never identify assignments or scopes.
Renaming a tag therefore changes presentation without rebinding references. The
SQLite table uses `AUTOINCREMENT` (or an equivalent durable sequence) so deleting
the highest tag cannot hand its native ID to a later tag.

Native input is normalized by applying Unicode NFKC, stripping leading and
trailing whitespace, collapsing each internal whitespace run to one ASCII
space, and rejecting the empty result. `label_key` is the normalized display
label followed by Unicode `casefold()`. Native create and rename reject a live
tag with the same `label_key`, excluding the tag being renamed.

Compatibility creation retains its current, narrower contract: strip leading
and trailing whitespace, reject blank, preserve case and internal whitespace,
and reject only an exact live-label duplicate on that surface. It creates a new
native identity and one surface projection. A compatibility write never finds
or merges a native tag by label. Consequently compatibility-created and migrated
tags may be native-label collisions; native reads return each identity
separately and clients key them by ID. Native writes cannot create another such
collision and can resolve an inherited one by renaming either identity. Because
compatibility and migration may create collisions, `label_key` cannot carry an
unconditional database unique constraint; the native write service enforces
native uniqueness against all live rows.

### 2. Existing compatibility rows migrate one for one

Migration `0020_native_tags`, after reserved migration
`0019_notifier_events`, adds the native tag and assignment tables and evolves
`compat_tags` into the projection table. For every existing `compat_tags` row,
ordered by its current internal primary key, it creates exactly one native tag
and points that row at it. It does not group by label, surface, remote ID, or a
normalized value.

The existing `surface`, `remote_id`, and `label` values remain unchanged. A
schema-valid legacy value that would fail new native validation is grandfathered
rather than rewritten or blocking the upgrade. The migration creates no target
assignment and no indexer scope. Immediately after migration, compatibility tag
lists are byte-for-byte equivalent and every compatibility library target still
answers an empty tag array.

The evolved projection keeps:

- one live row per `(surface, remote_id)`;
- at most one live projection per `(surface, tag_id)`;
- an exact-label unique index per surface over live rows; and
- a nullable `tag_id` plus `retired` state so deletion can preserve a tombstone.

Remote IDs allocate above the highest ID ever used on that surface, retired
rows included. Retirement clears `tag_id`, retains the remote ID and historical
surface label, excludes the row from reads, and permits the label to be used by
a later live row. An old remote ID is never rebound.

This refines ADR-0025's allocation timing for tags. A native tag does not appear
on either compatibility surface merely because it exists. A projection is
created on a write: compatibility tag creation creates it on that surface, and
target assignment creates it on each surface that already projects that target.
Compatibility reads never allocate IDs.

### 3. Assignments belong to opaque library targets

`target_tag_assignments` is a set keyed by `(owner, target_key, tag_id)`, the
durable identity carried by `LibraryTarget`. It deliberately does not key on
`library_targets.id`: aggregate replacement currently deletes and reinserts that
row in one transaction, while the same target identity survives. The application
store accepts and returns `LibraryTarget(owner, key)` and does not inspect
`movie_targets`, `tv_targets`, owner spellings, or media kind. It validates the
target before writes. Actual target removal explicitly deletes its assignments
in the library removal transaction; aggregate replacement leaves them intact.

When an assignment is written, the projection helper finds any live compatibility
target projection for the target's native key. It allocates the tag on those
surfaces in the same coordinated write. This is table-driven from existing
target projections, so assigning tags to movies and series uses one path and
adds no `if is_tv` branch to core.

The inverse write path is required too. Current movie and series insertion
allocates their target compatibility projection in the same transaction as the
target. If any future path gives an existing target a new surface projection,
that projection write must also allocate mappings for all tags already assigned
to the target before it commits. Assignment writes and target-projection writes
therefore maintain the same invariant from either direction: every assigned tag
has a mapping on every surface that can read the target. Reads never repair it.

A newly required surface mapping uses the native display label when that exact
label is free. If a distinct compatibility identity already owns it, the new
projection uses `"<label> [solarr-<tag-id>]"`; a numeric suffix is added only if
that alias is itself occupied. Existing projected labels are never changed by
this allocation. Thus two legacy tags with the same label can both cross to the
other surface without merging or stealing one another's remote ID.

### 4. Native operations own the complete lifecycle

The native API supports list, create, rename, delete, reading a target's tag
IDs, and replacing a target's complete assignment set. Assignment writes first
resolve every submitted ID and the target, then commit the replacement and any
needed projections atomically. An empty set explicitly removes all assignments;
an omitted assignment field on an unrelated target update changes nothing.
Unknown target or tag IDs reject the whole operation, leaving assignments and
projections unchanged.

A native rename updates the native label and every live surface label in one
write. Each surface uses the collision rule from Decision 3, so a rename cannot
merge identities. Compatibility item update remains unimplemented until the
capture prerequisite in Decision 6 is met; compatibility-created tags are
renamed through the native API.

Deleting a tag is allowed only when no target assignment or other scope refers
to it. The refusal identifies reference kinds and counts, without silently
removing them; natively it is `422` with a coded `detail`
(`{"code": "tag_referenced", "titles", "indexers", "message"}`).
Deleting an unused tag retires all compatibility projections and then deletes
the native row. Database foreign keys use `RESTRICT` for tag
references as the final guard. Actual target deletion removes that target's
assignment rows explicitly; replacement of the same target identity does not.

Indexer-scope references come under the same rule: an indexer scope is
removed explicitly before its tag can be deleted. A failed or incomplete
reference report must still fail closed at the foreign key; deletion can never
turn a scoped indexer into an unrestricted one.

### 5. Compatibility assignments translate at the transport boundary

Existing compatibility collection behavior remains surface-local:

- `GET /{surface}/api/v3/tag` lists that surface's live mappings in remote-ID
  order and returns the stored surface label and remote ID;
- `POST /{surface}/api/v3/tag` preserves current validation, response, Location
  header, independent numbering, and restart behavior; and
- no item tag routes are added from the OpenAPI document alone.

The pinned Sonarr 4.0.19.2979 and Radarr 6.3.0.10514 captures establish the
compatibility replacement rule. Movie/series update replaces the complete tag
array; omission and an explicit empty array both clear it. A known surface ID is
translated to its native identity. An unknown positive ID is accepted and kept
as an inert, surface-local unresolved reference, then returned unchanged by
compatibility reads. It neither creates a native tag nor affects native filters
or indexer eligibility. A later tag creation using that remote ID does not
silently resolve the old reference; only another explicit compatibility
assignment write translates the then-known ID.

Native full replacement still rejects every unknown native ID atomically and
clears any unresolved compatibility references for the target. Compatibility
library reads combine live native projections with unresolved IDs for the
addressed surface, ordered by remote ID. They never emit a native ID or an ID
from the other surface.

### 6. Compatibility expansion needs captured, executable evidence

The bundled OpenAPI schemas establish available fields and verbs, but not runtime
validation, status, error, or replacement semantics. The pinned assignment
capture is retained under `tests/fixtures/compat_scope/tag_assignments/`, with
its standalone reproducer in `docker/compat-capture/capture_tags.py`. It covers
known, omitted, explicit-empty, and unknown-ID updates on both surfaces. Item
tag `PUT`/`DELETE` remains out of scope unless a later slice captures and pins it.

## Executable contract cases

1. **One-for-one upgrade:** seed Sonarr `(1, "request")`, Radarr
   `(1, "request")`, and Sonarr `(2, "REQUEST")`; upgrade a copied database;
   assert three native IDs, the same three surface/id/label triples, no target
   assignments, empty library tag arrays, and unchanged collection responses.
2. **Independent creation:** create the same exact label on Sonarr and Radarr;
   assert separate native IDs and remote ID sequences. Repeating it on the same
   surface fails exactly as today and restart preserves both resources.
3. **Native normalization:** native create of `"  Kids\u00a0  TV "` stores
   `"Kids TV"`; subsequent create or rename to any NFKC/casefold-equivalent
   spelling fails without changing either tag.
4. **Target isolation and persistence:** assign one native tag to a movie and a
   different one to a series through the same service; reload and restart;
   assert only the addressed target owns each tag and no item-level assignment
   was invented.
5. **Surface round trip:** with captured fixtures installed, assign a Sonarr
   remote tag ID through a series write and a Radarr ID through a movie write;
   assert native assignment readback and the same remote IDs in compatibility
   library reads after restart.
6. **Cross-surface collision:** start with distinct same-label legacy tags on
   both surfaces, assign each natively to a target on the other surface, and
   assert distinct native identities, preserved original mappings, new unique
   aliases, and correct assignment readback on both surfaces.
7. **Native atomic invalid writes and compatible opaque IDs:** replace a native
   assignment set with one known and one unknown native ID and assert an
   explicit validation error, unchanged assignments, and no new projection.
   Through compatibility, assign an unknown positive surface ID and assert it
   round-trips unchanged without creating a native identity or scope match.
8. **Referenced deletion:** attempt to delete a tag assigned to two targets;
   assert refusal with target reference count and unchanged assignments and
   compatibility mappings. Repeat with an indexer scope and
   assert the same fail-closed behavior.
9. **Unused deletion and retirement:** delete an unreferenced projected tag,
   create another, and assert the old remote ID is absent and never reused,
   while all unrelated tags, assignments, targets, and surface mappings are
   unchanged.
10. **Filter and cost boundary:** filter by one or more native tag IDs before
    pagination. Multiple selected IDs match a target when it has **any** selected
    tag (OR); that result intersects at target level with title, type, missing,
    and cutoff filters. Assert correct totals, explicit failure for an unknown
    ID, empty selection as no tag filter, and bounded bulk reads rather than
    per-target tag queries.

## Delivery ownership

The first slice owns migration `0020_native_tags`, the tag/assignment/projection store,
native lifecycle and assignment routes, generated client, target controls,
library filtering, compatibility translation proven by Decision 6, and the ten
contract cases above. It exposes one host query for `tag_ids(target)` and one
validated replacement command; consumers do not query ORM rows directly.

The indexer-scope slice owns the indexer-scope rows included in migration
`0020_native_tags`,
indexer configuration API/client/editor, and shared manual/automatic search eligibility. It consumes
the first slice's target tag query, adds its reference rows to delete reporting, and proves
that excluded adapters receive zero calls. It does not change tag identity,
normalization, compatibility mapping, or target assignment semantics.

## Consequences

- Compatibility labels and IDs remain transport projections; native code uses
  stable tag IDs and opaque target identities.
- Legacy and compatibility-created label collisions remain visible rather than
  being silently merged. Native clients must key rows by ID.
- A tag can gain different labels on the two compatibility surfaces only when a
  collision makes that necessary. The native label remains authoritative for
  native UI and filtering.
- Reference checks and restrictive foreign keys make tag deletion explicit and
  prevent scope widening.
- ADR completion defines the contract only. It is delivered when the first slice's
  organization and the second's runtime indexer eligibility both pass.

## Alternatives considered

**Merge legacy rows by normalized label.** Rejected because labels were scoped
per surface. It would turn two independently created identities and remote IDs
into one tag without user intent.

**Keep compatibility tags inert beside a second native model.** Rejected because
library assignment would then need two tag systems, and a compatibility-created
tag could not round-trip through native filtering or future indexer scopes.

**Project every native tag onto both surfaces at creation.** Rejected because a
Sonarr-only tag currently remains absent from Radarr. Projection on assignment
preserves that behavior while keeping reads free of writes.

**Cascade delete assignments and scopes.** Rejected because removing a tag could
silently broaden a search scope. Explicit unassignment is required first.

**Use labels as assignment keys.** Rejected because rename would rewrite every
reference and inherited collisions would remain ambiguous.
