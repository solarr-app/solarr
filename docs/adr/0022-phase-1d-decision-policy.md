# ADR-0022: Phase 1D slicing, quality profiles, and the release-decision policy

- Status: accepted
- Date: 2026-08-22
- Scope: Phase 1D — the ordered slices, the quality-definition and profile
  seam, custom-format compatibility level, the release-decision policy, the
  durable acquisition queue, item file state, and importer isolation
- Builds on: ADRs 0014–0015, 0017–0018, 0020–0021
- Resolves: PLAN.md Open Question 3 (custom-format compatibility level), which
  PLAN.md requires be decided at Phase 1D start rather than implicitly by the
  first 1D commit

## Context

Phase 1C ended with an acquisition pipeline that works and a decision policy
that does not: `AcquisitionService` picks the candidate with the most seeders
and, failing that, the largest size. That was honest for a tracer whose point
was the plumbing, and ADR-0021 said so. Phase 1D is where the pipeline stops
being a tracer: quality profiles, custom formats, the upgrade loop, a durable
queue, the second download-client protocol, the Sonarr/Radarr importers, and
native breadth over all of it.

Every one of those touches the same seam — what makes one release better than
another — so the policy is decided once, here, before any of it lands. Three
constraints are inherited and non-negotiable:

- Core stays media-kind-blind (ADR-0015). Nothing in the decision policy may
  read an episode field, an edition, or an owner literal. Profiles are
  therefore one unified concept, not a TV profile and a movie profile.
- Acquisition selects plugin instances by contract kind and capabilities only
  (ADR-0020 Decision 1). Quality and format policy never widens that to plugin
  identity.
- Plugins own no tables and no migrations (PLAN §4.6). All of Phase 1D's new
  state is host-owned.

## Decision 1: custom formats are redesigned, with score-level compatibility

PLAN.md Open Question 3 asked whether custom formats should be bug-for-bug
compatible with upstream scoring or a cleaner redesign plus a translating
importer. Resolved: **redesign the representation, keep the arithmetic.**

The distinction matters because two different things travel under the name
"custom format compatibility":

- The **arithmetic** — a release's format score is the sum of the profile's
  scores for every custom format that matches it; a profile has a minimum
  score below which nothing is grabbed, and a cutoff score above which
  upgrading stops. This is what the TRaSH guides encode and what Recyclarr
  synchronizes. Users' accumulated scores are only meaningful if this transfers
  exactly, so Solarr adopts it unchanged, including the sign conventions that
  make negative scores a veto-by-degree rather than a hard block.
- The **representation** — upstream models a specification as an
  implementation name plus an untyped field bag, validated at the ORM edge and
  interpreted by a switch. That shape exists because it grew alongside a
  reflection-driven UI, and copying it would push an untyped field bag through
  the middle of Solarr's decision path and freeze upstream's accidents there
  permanently. Solarr models specifications as typed, immutable values
  evaluated against a `ParsedRelease` plus the release metadata the indexer
  supplied.

Bug-for-bug compatibility is explicitly *not* adopted for specification
matching semantics where upstream's behavior is an artifact rather than an
intent. Every such divergence is recorded in `docs/divergences.md` alongside
the parser's, with the upstream behavior, ours, and the reason.

The importer (1D.6) is therefore a translator, and losslessness is defined
concretely: for every upstream custom format it stores the upstream document
verbatim, emits the typed Solarr equivalent for each specification it can
express, and reports every specification it cannot as a named entry in a
translation report. An unexpressible specification is never silently dropped
and never silently weakened to "matches everything" — the format it belongs to
is imported disabled, with the report saying why. Growing expressiveness later
can re-derive from the retained documents without asking the user to
re-import.

## Decision 2: quality is ranked by a data registry; revisions only tiebreak

The parser already produces `Quality(source, resolution, modifier, revision)`.
Phase 1D adds a host-owned **quality-definition registry**: an ordered set of
definitions, each a stable id, a display name, and the
`(source, resolution, modifier)` combinations it covers. Rank is the
definition's position in that registry, not the declaration order of a parser
enum — the parser's enums are a parsing vocabulary and must stay free to grow
without reordering anyone's library policy.

A `Revision` (proper/repack/REAL/version) never changes a definition's rank. It
is a tiebreak *within* one definition, which is what makes "a REPACK of the
same quality is an upgrade" true and "a REPACK of a worse quality is an
upgrade" false. Combining them into one scalar is exactly the confusion this
separation avoids.

A profile is one unified, media-kind-blind record:

- an ordered list of **groups**, each one or more quality definitions treated
  as equal in rank (this is how "any 1080p web source" is expressed without
  inventing a second ranking axis),
- `cutoff` — the group at which the item is considered satisfied,
- `upgrade_allowed`,
- `min_format_score` and `cutoff_format_score`,
- a language preference.

A quality the profile does not list is not "rank zero", it is **not allowed**:
the difference is the difference between grabbing a CAM as a last resort and
never grabbing one. Profiles are assigned per `LibraryTarget` through a
core-owned association keyed on the target row, so assignment costs a media
module nothing and teaches core nothing about media kind.

## Decision 3: the decision policy is ordered gates, then an ordered ranking

Gates, in order; the first failure rejects the candidate with a recorded
reason, and the recorded reason is part of the contract because a user's first
question about a release that was not grabbed is always "why not":

1. a claim from the target's own module covers exactly the requested items
   (unchanged from ADR-0021),
2. the release's parsed quality maps to a known definition **and** that
   definition is in the profile,
3. every custom format with a required specification that fails to match
   rejects the release; the remaining matched formats sum to a score that must
   reach `min_format_score`,
4. if the item already has a file, the candidate must be strictly better than
   it under the ranking below — an equal release is not an upgrade.

> Amended 2026-10-11: every recorded rejection carries a stable
> `category` beside its reason — `mismatch` (not this title, the requested
> items or pack shape), `quality`, `language`, `format_score`,
> `not_upgrade`, `size`, `blocklisted`, `downloading`, and `other` for a
> refusal recorded before categories existed. The gate that refuses sets it
> (`solarr.queue.RejectionCategory`); it is stored in
> `acquisition_rejections.category` and projected on the native queue. The
> reason stays English for a person; clients group and choose a next step by
> the category and never parse the reason. A category is added only with a
> new gate, and an unknown stored value reads as `other`. Rejected: grouping
> by reason text in the client, which breaks on any rewording or
> translation.

Surviving candidates are ranked by, in order: profile group rank, format score,
revision, then protocol preference, then seeders and size. The 1C.3
seeders-and-size comparison is not deleted; it is demoted to what it always
was — a tiebreak between releases that policy considers equivalent.

> Amended 2026-10-18: **automatic and manual selection order
> releases by upstream's `DownloadDecisionComparer` chain.** Verified against
> `src/NzbDrone.Core/DecisionEngine/DownloadDecisionComparer.cs` on `develop`:
> Sonarr at `c0e8597189fa14c238f76d9d6377c8e7f549aff8` and Radarr at
> `405ae77070754b55dd842c9d053da2a134cfb426` (the last commits to the file;
> read 2026-10-18), with `TorznabRssParser.GetPeers`, `ReleaseInfo.Age`/
> `AgeHours` and the default delay profile (migration `070_delay_profile`,
> `PreferredProtocol = 1`, usenet) from Sonarr `develop`. Upstream sorts
> descending, so every key below is higher-is-better, first difference wins:
>
> 1. **Quality** — the profile group rank; qualities in one group tie, as
>    `QualityIndex.CompareTo` without group order.
> 2. **Revision** — `revision_key` (REAL, then version). Upstream compares it
>    inside `CompareQuality` unless *Propers and repacks* is *Do not prefer*;
>    Solarr has no such setting and behaves as the default
>    (*Prefer and upgrade*). This corrects the order stated above: the
>    revision comes **before** the custom-format score, so a repack beats a
>    higher-scored first release of the same quality group.
> 3. **Custom-format score.**
> 4. **Protocol** — the preferred protocol first. Solarr has no delay
>    profiles, so the preference is upstream's default, usenet
>    (`solarr.release_order.PREFERRED_PROTOCOL`).
> 5. **The media module's preference** (`ClaimScopedModule.claim_preference`),
>    Sonarr only: `CompareEpisodeCount` (a full season, then fewer episodes,
>    more for an absolute-numbered series) then `CompareEpisodeNumber` (the
>    lowest first episode number, none counting as 0). Movies state none, as
>    Radarr has neither comparer; core never asks the media kind.
> 6. **Indexer priority** — Solarr has no indexer priority setting, so every
>    indexer ties, as on a stock install where all are 25. Divergence until a
>    priority exists.
> 7. **Indexer flags** (Radarr only, freeleech and the like scoring 2, half
>    leech 1) — applied upstream only when *Prefer indexer flags* is on, which
>    defaults off. Solarr reads no flags and has no such setting, so it
>    behaves as the default.
> 8. **Torrent peers**, between two torrents only: seeders then peers, each
>    bucketed `Round(Log10(n))` (0 for unknown or none; .NET and Python both
>    round half to even), so 4 and 31 seeders tie and 32 beats both. Peers is
>    the indexer's `peers` attribute, else seeders + leechers when both are
>    stated.
> 9. **Usenet age**, between two usenet releases only: under an hour 1000, up
>    to 24 hours 100, up to seven whole days 10, then `-Round(Log10(days))`.
>    The date is a Newznab item's `usenetdate` attribute, else its `pubDate`
>    (`NewznabRssParser.GetPublishDate`); a Torznab item's `pubDate`. RFC 2822
>    or ISO 8601, zoneless read as UTC. Upstream refuses a feed item without a
>    `pubDate`; Solarr keeps it and ranks an undated post below every dated
>    one.
> 10. **Preferred size** — `solarr.sizes.size_rank` (ADR-0048
>     amendment).
>
> Before this amendment the keys were profile ordering (score before
> revision), the module preference, raw seeders, then size: one extra seeder
> outranked the preferred size, and protocol and age never counted.
> `Release` gains optional `peers` and `published` (timezone-aware) fields,
> additive to plugin contract version 1, and the built-in Newznab/Torznab
> adapter reads them. Neither is stored: they only order a search's results.
> Only native selection changes; the compat surfaces are untouched.
>
> Amended 2026-10-18: **the upgrade gate (gate 4) compares the
> revision before the score too.** Verified against
> `src/NzbDrone.Core/DecisionEngine/Specifications/UpgradableSpecification.cs`
> and `Qualities/QualityModelComparer.cs` (Sonarr `c0e8597`, Radarr `405ae77`;
> the two `IsUpgradable` bodies are identical), with Sonarr's import
> `EpisodeImport/Specifications/UpgradeSpecification.cs`. `IsUpgradable`
> compares the quality by group, then the revision across the whole group
> (not only the identical quality), then the score: a lower revision is
> `BetterRevision` whatever it scores, a higher one is accepted before the
> score, the cutoff score and the minimum increase are read.
> `ReleaseGrade.ordering` is now quality rank, revision, score, as
> `_ordered` already was. One deliberate divergence, as ADR-0058 made for a
> revision of the identical quality: upstream's import refuses a lower score
> in the same quality group, so the gate refuses a higher revision of another
> quality in the group that scores below the present file, rather than grab
> what can never import. A revision of the identical quality still passes
> `_revision_refusal` (release group, file age) first.
>
> `Release.protocol` is read case-insensitively: the contract strips and
> case-folds it, and a manifest's capabilities likewise (ADR-0021 Decision
> 1), so a plugin's `"Torrent"` ranks and is routed as `"torrent"`. A protocol other
> than torrent or usenet
> stays allowed; it ranks as a protocol that is not the preferred one, with
> no peer or age key, since upstream has no such protocol to compare.

## Decision 4: the acquisition queue and history are host-owned durable state

The in-memory dict of ADR-0021 becomes three host-owned tables — the
acquisition itself, its recorded rejections, and an append-only history of
transitions. Every transition passes through `WriteCoordinator`, which
ADR-0020's slice already made reentrant, so a composite transition is one
critical section.

The stored acquisition holds the target's owner and key and its item keys as
opaque strings, exactly as core already handles them. On rehydration the
owning module re-expands the target; no episode number, edition, or media-kind
field is ever persisted in a core table. A second host over the same database
therefore resumes a grabbed transfer without knowing what kind of thing it is
transferring, which is the same property Phase 1A established for claims and
the reason it was established.

History is append-only and separate from the queue: the queue answers "what is
happening", history answers "what happened", and collapsing them is how
upstream lost the ability to say why a file was replaced six months ago.

## Decision 5: item file state stores the definition, not the rank

Each media item may have one present file, recorded in a core-owned table:
path, size, the matched quality **definition id**, the parsed revision, the
format score at import time, and the acquisition it came from.

Storing the definition id rather than a rank means re-ordering a profile
changes what counts as an upgrade immediately and retroactively, with no
migration and no rescan. Storing the format score as-of-import is the opposite
choice, deliberately: it is a historical fact about a decision, and
recomputing it on read would make the upgrade loop's own history unreadable
after any format edit. Where the current score matters — the cutoff-unmet
query — it is recomputed from the retained parse, not read from this column.
(Amended by [ADR-0058](0058-cutoff-unmet-and-upgrade-parity.md): the Wanted
cutoff-unmet query is quality alone, as upstream; the score is recomputed for
RSS grabs and the upgrade gate.)
(Amended by [ADR-0085](0085-partial-season-packs.md): a whole-season pack may keep
some present files, and import then also refuses a worse quality over a file the
profile does not list.)

## Decision 6: importers read the upstream database offline and never write it

An importer opens the Sonarr or Radarr SQLite file read-only, holds no Solarr
write lock while reading, and performs its Solarr writes through the ordinary
services and the write coordinator afterwards. It never runs migrations
against, or writes to, the source file — a user's live Sonarr must survive
being imported from.

Idempotence is by explicit mapping: one core table records
`(source, source_kind, source_id) -> native key` for everything imported, so a
second run reconciles rather than duplicating. "Reconciles" means it updates
what upstream changed and reports what it would have had to destroy, rather
than destroying it.

## Decision 7: the 1D slice order

Ordered, each independently qualified and committed, each with its named
evidence recorded per ADR-0014:

1. **1D.1** quality definitions, unified profiles, profile-driven selection
   replacing the seeders sort
2. **1D.2** custom formats, typed specifications, per-profile scores
3. **1D.3** durable acquisition queue and history
4. **1D.4** item file state, cutoff-unmet, the upgrade loop
5. **1D.5** SABnzbd — the second protocol and the exit criteria's second client
6. **1D.6** Sonarr and Radarr database importers
7. **1D.7** native API and CLI breadth over every 1D surface
8. **1D.8** the Phase 1 exit dossier and the full Docker loop

The order is forced, not preferred: the upgrade loop cannot exist before there
is a ranking to be below (1D.1) and a file record to compare against (1D.4);
the importers cannot translate profiles and formats into models that do not
exist yet (1D.1–2); and the exit dossier is evidence over all of it.

**Phase 1 exit is not agent-completable.** PLAN.md's exit criteria end with
"dogfooded by maintainers on real libraries". 1D.8 delivers every automatable
part of that gate and states the maintainer-run remainder explicitly. Claiming
Phase 1 complete without it would be exactly the fake-completion the phase
gates exist to prevent.

## Rejected alternatives

- **Bug-for-bug custom-format compatibility.** Rejected: it would put an
  untyped field bag in the decision path forever to preserve behaviors nobody
  chose. Score arithmetic — the part users' data actually depends on — is
  preserved instead.
- **A clean-slate scoring model.** Rejected: it silently invalidates every
  TRaSH-guide score a user imports, which is worse than a representation
  users never see.
- **Ranking quality by parser enum order.** Rejected: it couples library
  policy to a parsing vocabulary and makes any parser enum addition a
  behavioral change for every existing profile.
- **Per-media-type profiles.** Rejected: it is the `if is_tv:` branch wearing
  a schema, and the unified model is the thesis.
- **One combined quality-plus-revision scalar.** Rejected: it makes a repack of
  a worse source outrank the better source.
- **Queue state in plugin-owned storage.** Rejected by PLAN §4.6; plugins own
  no tables, and a durable queue that a plugin could rewrite is not durable.
- **Collapsing queue and history into one table.** Rejected: it trades the
  ability to answer "why was this replaced" for one fewer table.

## Acceptance gates

- No media-kind conditional, episode field, edition field, or owner literal
  appears in profile, format, decision, queue, or file-state code; the existing
  owner-branch AST test covers the new modules.
- The quality registry is data: adding a definition changes no decision code.
- A release rejected by any gate carries the gate's reason into the recorded
  rejection and the native projection.
- A grabbed acquisition is resumed by a second host over the same database.
- An importer run against a fixture upstream database leaves that file
  byte-identical, and a second run is a no-op.
- Every slice records fresh pytest, strict basedpyright, ruff, and
  `uv lock --check` results plus its named artifact.
