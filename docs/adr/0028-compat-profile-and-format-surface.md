# ADR-0028: what the compatibility profile and custom-format surface may answer

- Status: accepted
- Date: 2026-08-23
- Scope: how `qualitydefinition`, `customformat`, and `qualityprofile` are read
  and written on `/{surface}/api/v3`, and which of the values Recyclarr manages
  become native concepts
- Builds on: ADRs 0018 (compat surfaces are inbound transports), 0022
  (redesigned quality/custom-format representation, score-level compatibility),
  0025 (surface-scoped id projection), 0026 (what a compat read may answer)
- Required by: PLAN §5 Phase 2 slice 2.5

## Context

Slice 2.5 owes seven recorded operations: `qualitydefinition` read and
`PUT .../update`, `customformat` read and create, and `qualityprofile` read,
`schema`, and `PUT .../{id}`. Recyclarr is the only captured client of all
seven, and slice 2.0 promoted it to exit-gating precisely because it needs
nothing beyond this slice and 2.2.

Three properties of the capture drive every decision below.

**The two upstream applications disagree about their own quality tables.**
Sonarr's `qualitydefinition` answers 22 rows; Radarr's answers 30. The same
quality carries a different integer id on each surface (`Bluray-480p` is 13 on
Sonarr and 20 on Radarr), the source spellings differ (`television`/`web`
versus `tv`/`webdl`), Sonarr's `quality` object has no `modifier` key at all
while Radarr's always does, Radarr has qualities Solarr has no definition for
(`DVD-R`) and Sonarr has none Radarr lacks, and the default size limits differ
row by row (`Bluray-1080p` is `minSize` 4 on Sonarr and 0 on Radarr). This is
the same fact the importers already record — "the two applications number their
source enum differently, which is the clearest argument available for not
letting either numbering into core" — met from the other direction.

**Their default profiles disagree too.** Both surfaces answer six profiles with
the same six names, and the same-named profiles are different policies: Radarr's
`Any` allows `CAM`, `WORKPRINT`, `DVD-R`, both remuxes and `BR-DISK` and runs up
to 2160p, while Sonarr's `Any` stops at `Bluray-1080p` and allows none of the
theatrical leaks. Their `WEB` groups even order their members differently
(Sonarr lists WEBRip before WEBDL, Radarr the reverse). Solarr has one profile
set, shared by both surfaces (ADR-0025's `QUALITY_PROFILE_PROJECTIONS` gives one
profile an id on each), so at most one of those two captured answers can be
reproduced.

**Upstream states size limits in megabytes per minute of runtime.** ADR-0026
Decision 2 leaves `runtime` absent on both library surfaces, and the reason is
not laziness: nothing on disk has to exist for Solarr to know a series, and no
metadata provider exists yet, so there is no runtime to divide by. A size limit
in MB/minute is therefore not merely unused here — it is not evaluable.

## Decision

### 1. The per-surface quality table is a generated asset

`src/solarr/compat/quality_schema.json` is generated from the slice 2.0 fixtures
by `tools/extract_compat_quality_schema.py`, exactly as `indexer_schema.json`
is, and `compat/qualities.py` is the only reader of it. It carries, per
surface and in upstream's own weight order: the row's compat id, upstream
quality id, name, source string, resolution, whether the `quality` object
carries a `modifier` key and its value, `title`, `weight`, and the default
`minSize`/`maxSize`/`preferredSize` **including their absence** — the capture
omits `maxSize` and `preferredSize` on Radarr's top rows and on several of
Sonarr's, and an omitted key is a different answer from a null one. It also
carries upstream's default group layout — group name and member quality ids —
read off the captured `qualityprofile` items rather than typed again.

Rejected: hand-writing the tables in Python next to the importer's
`_QUALITY_IDS`. Hand-copying 52 rows of upstream data whose only source of truth
is a fixture in this repository is how a re-capture silently stops matching. The
asset makes a re-capture a regenerate-and-diff.

### 2. `qualitydefinition` ids come from the table, not from the projection

ADR-0025's `compat_resource_ids` exists to give a *native record* a durable
surface id. A quality definition row is not a native record: it is upstream's
own static enumeration of upstream's own qualities, and its id is upstream's own
numbering of it (Sonarr's `Unknown` is definition 1 because it is first by
weight). The ids therefore come from the asset, and no projection row is
allocated for the `qualitydefinition` resource.

Rejected: projecting each native `QualityDefinition` and allocating an id per
surface. It would give Solarr's `bluray-576p` two ids nobody asked for and make
the answer depend on write order rather than on upstream's table, and it cannot
express Radarr's `DVD-R` — a row that must appear on the surface and has no
native definition behind it.

### 3. Size limits are compat-local state, and the reason is runtime

Superseded by [ADR-0048](0048-enforced-quality-size-limits.md): metadata now
states runtime, and the stored limits are enforced.

`minSize`, `maxSize` and `preferredSize` are stored per `(surface, upstream
quality id)` in a host-owned table, defaulting to the asset's captured values,
and nothing in `solarr.decision` consults them. They are not made native
concepts.

This is a deliberate exception to ADR-0026 Decision 1's instinct — the one that
turned identification and location into native fields — and the difference is
evaluability, not taste. A path or a TVDB id is a fact Solarr can hold and
answer. A limit of "35 MB per minute" can only be applied to a release by
dividing its size by the runtime of what it contains, and ADR-0026 Decision 2
established that Solarr has no runtime for any item and will not invent one.
Promoting the limits to native policy would therefore create a profile field
that no gate could ever read — the layer-that-asserts-a-property-it-does-not-have
that slice 2.3's cleanup pass deleted a whole service for.

What the surface does instead is round-trip them faithfully: what Recyclarr
writes is what a later read answers, per surface, durably. The consequence is
stated rather than hidden — **configuring size limits through Recyclarr does not
yet change which releases Solarr grabs** — and it is undone by the slice that
brings runtime with a `MetadataProvider`, at which point the limits become
profile-adjacent native policy and this decision is superseded.

Rejected: refusing the write (a 400 would fail Recyclarr's sync and the phase
gate with it), and accepting it into nowhere (a write that reads back as the
default is indistinguishable from data loss).

### 4. `PUT qualitydefinition/update` answers the table as it stood

The captured `202` bodies are byte-identical to the `GET` bodies recorded
moments earlier, on both surfaces, and Recyclarr's submitted `minSize` values
are absent from them: Sonarr answered `HDTV-720p` `minSize` 3 to a request that
set it to 10. Upstream accepts the write and answers the resource unchanged,
which is what `202 Accepted` says it does.

Solarr mirrors that: it applies the write and answers the snapshot taken when
the request arrived. AGENTS.md's rule is that compat surfaces mirror upstream
behaviour exactly, including non-RESTful quirks, and this is one. The following
`GET` shows the submitted values, and a test pins both halves so the quirk
cannot decay into a write that was never applied.

Rejected: answering the applied values with a declared tolerance per changed
row. It reads better as REST and is a worse mirror, and it would need a
tolerance whose reason is "we chose not to match a recorded body we could have
matched".

### 5. Custom formats project through `compat_resource_ids`

Unlike a quality definition, a custom format *is* a native record with a native
key, so it is projected the way a quality profile is (ADR-0025 Decision 4):
allocated inside the same transaction as the write, in `CustomFormatStore`, so
the native API, the CLI, the importers and this surface all get the id without
knowing the projection exists; retired as a tombstone; never allocated by a
read. Migration 0014 backfills existing formats in insertion order — the order
of `custom_formats.id` — exactly as migration 0012 does for profiles, and for
0012's reason: an upgraded host and a fresh one must hand out the same integer
for the same record, and add order is the only thing that reproduces. That
premise is why `CustomFormatStore.replace` updates a format's row in place
instead of deleting and reinserting it, which would move the row to the end of
the sequence. (Migration 0010 numbered by key; both of these deliberately do
not.)

### 6. The custom-format resource's presentation is pinned only where captured

An upstream custom-format resource answers far more than it accepts: each
specification carries `implementationName`, an `infoLink`, and per-field
`order`, `label`, `helpText`, `type`, `advanced`, `privacy`, `isFloat`, and —
for a `select` field — the whole `selectOptions` enumeration. The capture
contains exactly two implementations, `ReleaseGroupSpecification` and
`SourceSpecification`, because those are what the TRaSH guides Recyclarr synced
happened to use.

Those two are pinned from the capture, in the same generated asset as the
quality table. Everything else is answered in one of two derived tiers, and the
answer says which by what it carries rather than by a flag in the asset:

1. **Pinned** — the addressed surface's own recorded template, verbatim.
2. **Borrowed** — the *other* surface's recorded template with `infoLink`
   substituted, which is the only part of it that differs by application. Note
   what this means in practice: the capture pinned both implementations against
   Sonarr and none against Radarr, so every Radarr specification answer today is
   a borrowed one.
3. **Structural** — implementation, a derived `implementationName`, an
   `infoLink`, and *no field metadata at all* (`fields` carries the values this
   specification states and nothing else). An implementation the capture never
   showed gets no invented labels, help text or `selectOptions`; the absence is
   the honest statement.

A specification implementation Solarr cannot express is refused on write
(Decision 8), so it never needs rendering at all.

Rejected: answering only the keys we have observed. A client that echoes the
resource back would then lose the fields, and Recyclarr's own equality check
compares what it sent against what it reads.

### 7. `minUpgradeFormatScore` becomes native, because it is evaluable

Every captured profile carries `minUpgradeFormatScore: 1`, and Recyclarr writes
it. Unlike a size limit, this one needs no input Solarr lacks: it is the minimum
custom-format score *increase* an upgrade must show, and `DecisionPolicy`
already computes both scores. `QualityProfile` therefore gains
`min_upgrade_format_score`, stored and migrated, and the upgrade gate refuses a
candidate that ties the present file's quality rank without beating its score by
at least that much. The default is upstream's `1`, which is what the current
strict-improvement behaviour already implies.

### 8. Writes translate or refuse; they never store half a document

`POST customformat` and `PUT qualityprofile/{id}` reuse the importer's
translation tables — the specification implementations, the per-surface source
and modifier and language and resolution enumerations, the per-surface quality
names — rather than growing a second copy in the opposite direction. Where the
importer *reports* what it cannot express (an import is a bulk migration whose
partial result is still worth having), a transport write *refuses* it in
upstream's validation-failure shape: the client is present, synchronous, and
about to record our `201` as agreement with what it sent.

### 9. The profile items projection is upstream's layout with our flags

A read answers the surface's whole table in the asset's default layout — every
row and every default group, present whether allowed or not, exactly as the
capture records — with `allowed` set from the native profile and `cutoff` mapped
from the native cutoff definition to that surface's quality id. A native
profile whose group ordering disagrees with the table's is still answered in
table order; its ranking is Solarr's, and nothing in the capture shows a tool
reading upstream's array position as a ranking. A native group that spans
definitions the default layout separates loses only the statement that those two
qualities are equal in rank, and that is written down here rather than in a
tolerance.

A write goes the other way: allowed items in the order submitted become the
native groups in that order, which is what the importer already does with the
same shape.

### 10. Only Sonarr's captured profiles are reproduced

Because the two applications' default profiles are different policies over
different tables, the seeded library reproduces **Sonarr's** six, and the Radarr
profile read's differences are declared tolerances naming this disagreement.
Sonarr's is chosen because Recyclarr's captured profile write is against Sonarr,
so it is the surface where a wrong projection would be invisible.

Rejected: seeding two profile sets, one per surface. Solarr has one, and
inventing per-surface profile storage to match a capture would put the
Sonarr/Radarr fork back into the data model — the thing the whole project
exists to undo.

### 11. Naming config is not in this slice

PLAN §5 listed "naming config" under 2.5. No captured request touches it: the
slice 2.0 capture drove Recyclarr with a TRaSH configuration that syncs custom
formats, scores and quality definitions, and nothing in any of the ten scenarios
reads or writes `config/naming`. It is therefore deferred to the slice that
captures a client using it, on the same rule the rest of Phase 2 follows —
implement what recorded traffic proves. PLAN is amended to say so rather than
left promising it.

### 12. Specification labels and the renaming flag are carried natively

Upstream names every specification inside a custom format ("Dual Audio", "Not a
WEB source"), and a format carries `includeCustomFormatWhenRenaming`. Neither
means anything to Solarr: the name is a label on a test whose behaviour is fully
described by its implementation and fields, and the flag belongs to a renaming
template Solarr does not have. Both are stored natively anyway —
`Specification.label` and `CustomFormat.include_when_renaming`, added by
migration 0014 — and answered back verbatim.

They are carried rather than dropped because a client's round trip has to
survive. Recyclarr posts a format and reads the collection back to decide what
still needs writing; a format that comes back with its specifications unnamed is
not the format it sent, so it writes again, every sync, forever. Storing two
fields it will never evaluate is much cheaper than an idempotent client that
never converges.

A condition with no label at all, as the native API and the web editor allow,
is listed under its implementation's name (`ReleaseTitleSpecification`), the
name the document export already gives it. Upstream refuses an empty condition
name on write, so the empty one stopped Sonarr's and Radarr's own editors
saving the format. A write naming a condition exactly that stores no label, so
reading the format and writing it back changes nothing.

Rejected: reconstructing a label from the implementation and fields. It would be
a guess that happens to match for TRaSH's own naming and diverge for everyone
else's, which is the worst of both — it looks like fidelity and is not.

Rejected: a compat-local side table keyed by format. The values come from and go
back to the same record on both surfaces, and are identical for both, so a
surface-scoped store would say something untrue about them (compare Decision 3,
where the values genuinely are compat-local because upstream's own units do not
translate).

## Consequences

- Recyclarr's full sync round-trips: custom formats, their scores, profile
  fields and quality-definition sizes all survive a write and read back.
- Size limits are inert policy until runtime exists. This is the one place in
  the slice where a client's configuration does not affect Solarr's behaviour,
  and it was recorded as an outstanding gap rather than as a
  finished surface.
- The Radarr profile read is verified in shape and id space but not in policy,
  because the policy it recorded belongs to an application whose defaults Solarr
  deliberately does not carry twice.
- `compat/quality_schema.json` joins `indexer_schema.json` as an upstream-derived
  asset: re-capturing against newer Sonarr/Radarr releases is a regenerate, a
  diff, and a decision about each changed row.
- One more upstream vocabulary lands in `compat/` and none in `storage/` or
  core: the size table is keyed on an upstream quality id, which is a compat
  concept, so its column names and its validation live behind this package.

## Alternatives considered

- **Make size limits native and enforce them.** Blocked by runtime, as above.
  Revisit with the `MetadataProvider`.
- **Answer a single unified quality table on both surfaces.** It would be one
  fewer asset and would fail both tools' reads: the ids and source spellings a
  client sends back are the surface's own.
- **Skip the `qualityprofile` items tree and answer an empty array.** Recyclarr
  reads the tree to decide which qualities to allow; Overseerr shows profile
  names from the same body. An empty tree passes the diff nowhere and breaks the
  exit-gating tool.
- **Store upstream's profile documents verbatim and answer them back.** It would
  match the capture perfectly and mean nothing: the profiles would no longer be
  the policy Solarr's decision engine uses, which is exactly the score-level
  compatibility ADR-0022 Decision 1 chose over document-level fidelity.

## Amendment: custom-format update and delete (2026-11-27)

The capture recorded only `customformat` read and create, but Recyclarr's sync
(`CustomFormatSyncOperation`) also adopts a listed format by name and `PUT`s
any difference, and deletes a format its cache holds that the guide dropped.
It counts only 400/404/409/422 as one format's rejection; this surface's 405
stopped the whole sync. Both surfaces now answer:

- `PUT customformat/{id}`: the create's rules, the unique-name rule
  skipping the format written, as upstream's `f.Id != v.Id`; `202` with the
  resource and a `Location`, as the captured indexer update answers. The
  native key and enabled flag stay, so every profile score stays with the
  format. An id the collection does not list is a bodiless `404`.
- `DELETE customformat/{id}`: removes the native format and retires its ids
  on both surfaces. Upstream's `DeleteFormat` returns `void`, so success is a
  `200` with no body; its service reads the format first
  (`_formatRepository.Get`), so an id it lacks, including a repeated delete,
  is the error pipeline's `404` ErrorModel, "CustomFormat with ID {id} does
  not exist" (`not_found_failure`, its stack-trace `description` withheld).
  The format's profile scores leave the compat profile with it, as upstream's
  `CustomFormatDeletedEvent` removes them.

Formats stayed shared by both surfaces (Decision 5), so syncing Sonarr's and
Radarr's guides against one host adopted one format per name, and a name both
guides define differently was rewritten by whichever surface synced last. The
next amendment scopes formats by media kind instead.

## Amendment: custom formats scoped by media kind (2026-11-28)

Amended by [ADR-0090](0090-media-reader-seam-and-quality-domains.md) Decision 4: `CustomFormat.media_kinds` now requires explicit media kinds rather than treating empty as every kind.

Sonarr and Radarr each hold their own formats, and TRaSH's guides rely on
that. Checked against TRaSH's JSON (Guides `1b0f1de`), 45 of the 204 names
both guides define still differ once each surface's source numbers are
translated. For example, `LQ` lists 101 release groups for Radarr and 31 for
Sonarr. With one shared format per name, a Sonarr sync stopped penalizing 83
of them for movies.

**A native format names the media kinds it judges.** `CustomFormat.media_kinds`
is a set of media-kind ids; empty, the default and every format's value after
migration 0050, means every kind. The core stays media-type blind. A kind is
an owner id of a registered media module, listed at `GET /api/v1/media-kinds`
so clients never hard-code movies and series. The core only asks
`applies_to(target.owner)`: a policy judges a title by the formats applying to
its owner. A name must be distinct only among formats sharing a kind, since no
release meets two formats that never do.

**The compat layer maps each surface to one kind** (`SURFACE_KINDS`: Radarr
to `movie`, Sonarr to `tv`):

- **Reads and profiles.** Each surface lists and scores only the formats
  applying to its kind. A profile write keeps the scores of formats the
  surface cannot see, as Decision 5 already did for formats upstream cannot
  express.
- **Create.** A create scopes the new format to the surface's kind. Its
  unique-name rule holds among that kind's formats.
- **Update.** A format judging only this kind is rewritten in
  place, as above. A format that other kinds share is **forked**: a write made through one
  application must not change what the other judges. The store gives this kind
  a copy under a new key, moves this surface's id to it, and copies every
  profile's score of the original. The original is narrowed to its remaining
  kinds. A write that changes nothing forks nothing, so a client re-sending
  what it read leaves a shared format shared. Condition order is no change,
  since upstream evaluates every condition wherever it sits.
- **Delete.** A delete narrows a shared format the same way, retiring only
  this surface's id. A format that judges nothing afterwards is removed.
- **Importers.** The Sonarr and Radarr importers scope each source's formats
  to that source's kind. Recovery adopts only a stored format
  applying to the kind. Re-importing onto a mapped format that other kinds
  also judge forks it like a compat write; when another format of that name
  already judges the kind, the format is left as it was and named in the
  report. A mapped format that no longer judges the source's kind, after a
  compat delete narrowed it, stays the other kinds' and the kind gets a new
  one. A re-imported profile keeps its scores for formats of other kinds,
  which the source never saw.

The fork and the narrowing are generic store steps (`CustomFormatStore.fork`
and `narrow`). Only the decision to use them lives in the compat layer. A
compat update or delete reads the format, decides, and writes inside one host
write (`CustomFormatService.atomically`), so two concurrent writes to one
shared format are decided one after the other rather than both from the
state before either.

The kinds are the owners the application composes a media module for
(`solarr.api.MEDIA_KINDS`), which the offline CLI reads too.

**Native writes take the kinds too.** A format body without `media_kinds`
creates a format for every kind, and on an update keeps the kinds the format
had, so a client that predates kinds cannot widen a scoped format.
`media_kinds` on `POST /api/v1/custom-formats/import` and `translate` scopes
the new formats. A document lands only on a stored format sharing one of
those kinds. When its name is held by another kind's format, it takes a
suffixed key beside it instead of conflicting. A replaced format keeps the
kinds it had. If it also judges kinds outside the import's, it is forked like
a compat write: the imported kinds get the copy, and the web page sends such a
document through this route rather than rewriting the format itself.

**Upgrading changes nothing until a surface writes.** Every existing format
judges every kind, so both surfaces list it as before. A shared format splits
the first time Sonarr's or Radarr's client changes or deletes it.

Rejected:

- **A copy per surface at every write.** This would double every native and
  web-made format, though most formats mean the same for every kind.
- **A boolean per application on the format.** This would write TV and movies
  into the core's format model, which the architecture's "no `if is_tv:`" rule
  forbids. A third media module would need a schema change.
