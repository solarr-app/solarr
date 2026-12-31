# Audiobook support: architecture and design

Status: accepted; all four plans are delivered (#85, #86, #89, #90, #97 and the
import notifications and Audiobookshelf pull request).

## Intent

Add first-class audiobook management to Solarr while keeping the core engine
generic around `LibraryTarget` and `MediaItem`. Adding a third, non-video media
type is the "Rule of Three" forcing function that surfaces every hidden video
assumption in core without breaking existing movie/TV workflows or Sonarr/Radarr
compatibility surfaces.

## Core architectural decisions

### 1. Media types stay first-party; integrations are plugins

Media types remain first-party in-repo modules behind an internal capability
registry (`MediaTypeRegistry` / `MediaTypeDescriptor`), while metadata providers
(Audible catalog, Hardcover, Open Library, etc.), indexers, notifiers, and media
servers (Audiobookshelf, Jellyfin) remain plugins through `solarr-plugin-api`.

Why not external media-type plugins:
- Plugins own no SQLite tables or Alembic migrations (`docs/architecture.md`).
- Core performs synchronous whole-library operations (`possible_targets`,
  `expand`, `presentations`) and owns crash-safe filesystem publication,
  deletion, and recovery.
- Removing a media-type plugin would orphan persisted library targets, assets,
  and history.
- Keeping opaque keys, narrow protocols, and an internal `MediaTypeRegistry`
  preserves the option to revisit external media types later without paying that
  complexity tax today.

### 2. Separate recording, edition, and asset identity

Audible and similar audiobook catalogs describe **specific recordings**, not
abstract literary works. Solarr does **not** attempt automatic cross-recording
work merging.

| Entity | Identity and responsibility |
| --- | --- |
| `LibraryTarget` | One added book entry with a stable local key (title, author(s), series/collection, publication year). Each catalog add creates its own target; Solarr never merges targets automatically. |
| `MediaItem` | Independently wanted **audiobook edition** under that target (1 default edition created on add, holding narrator, language, abridgement, runtime, release date, and catalog product ID such as Audible ASIN + marketplace region; additional edition slots remain explicit user-managed additions, matching ADR-0015/ADR-0024). |
| `ItemFile` + `item_file_parts` | Logical imported representation of one edition (quality, revision, release title, score, total size) plus `1..N` physical audio/managed companion files. |

Two recordings of the same novel (e.g. different narrators or GraphicAudio vs.
single narrator) coexist as separate targets (or explicit editions) without
refreshing either one overwriting the other's identity, files, monitoring, or
search criteria.

**Edition matching policy:**
- When a release name **explicitly contradicts** the edition (e.g., names
  `Abridged` for an unabridged edition, or names a different narrator or
  language), refuse it as a hard constraint—a higher bitrate must never replace
  an unabridged narration with an abridged one.
- When a release name **omits** narrator, language, or abridgement (common on
  real indexers where release names are less trustworthy than file metadata):
  **accept** at search time and verify embedded audio tags + total probed
  duration against the edition's metadata runtime at import (catching
  abridged/wrong recordings before placement).

### 3. Multi-file assets (supersedes ADR-0081 when Plan 2 lands)

Audiobooks arrive both as single `.m4b` files and as multi-file chapter/disc
directories (e.g. 40 `.mp3`/`.m4a` files). Meanwhile, Solarr already allows
several TV episode items to share one multi-episode video file. The real
inventory relationship is **many-to-many** between `MediaItem` and managed
file paths.

- Keep `item_files` as the logical per-item header so existing row IDs and
  Sonarr/Radarr `compat_resource_ids` stay intact.
- Add `item_file_parts` (`item_file_id`, `position`, `path`, `role`, `size`,
  `missing`; settled in ADR-0091) with non-unique paths and deduplicated path-based size
  accounting.
- Keep probed media facts solely in path-keyed `media_info` (ADR-0070) — never
  duplicate `media_info_json` onto part rows.
- Preserve all ADR-0081 migration invariants: never store device/inode as
  identity, never reuse `compat_resource_ids`, preserve/extend
  `target_revisions` and `catalog_generation` triggers, start migration only
  with no unfinished file-organization operation, and qualify on copied real
  data.
- Every path consumer (`acquisition_removal`, `unused_transfers`,
  `missing_files`, `file_organization`, `manual_import`, `library_summaries`,
  `cleanup`, `media_analysis` pruning) enumerates all parts of an item.
- `missing_files` distinguishes **present**, **incomplete** (e.g. chapter 17
  missing out of 40 — retain ownership of the other 39 chapters and do not
  auto-unmonitor), and **missing** (all primary parts gone).

### 4. Crash-safe per-unit publication and content classification

Move `VIDEO_SUFFIXES` and per-file video matching behind a media-owned
`ContentClassifier` / `ImportUnit` protocol:
- TV and Movie yield one `ImportUnit` per non-sample video file (preserving
  independent season-pack imports).
- Audiobook yields one multi-file `ImportUnit` per book (ordered by disc/track
  tags, falling back to natural filename order), rejects partial transfers or
  multi-book series bundles (checking completeness and total duration vs.
  edition runtime), and routes ambiguous sets to manual review.
- Multi-file publication uses an ADR-0052-style durable journal per unit: stage
  all parts, revalidate under `WriteCoordinator`, publish, commit inventory,
  then unlink superseded parts. Never swap whole directories (preserves
  unmanaged covers and Audiobookshelf `metadata.json`).
- `ffprobe` (`media_info.py`): ignore attached cover-art streams (`mjpeg`/`png`)
  when selecting primary video, add optional chapters and normalized audio tags
  as defaulted fields (without bumping `MEDIA_INFO_REVISION` for existing video
  rows), and let modules declare probe validity rules.
- Naming (`naming.py`): support multi-segment target folders targeting
  **Audiobookshelf's** canonical directory layout, including narrator in the
  folder name when known so two recordings of the same book never collide on
  disk:
  - In a series: `{Author}/{Series}/{Series Position:00} - {Book Title}` +
    optional narrator segment formatted in braces (`{Narrator}`) **only when
    narrator is non-empty** (note: literal `{{Narrator}}` escapes braces and
    `{{{Narrator}}}` leaves empty `{}` when unknown, so Plan 3 adds
    non-empty-only wrapper support in `_naming.py` for ABS's `{Narrator}`
    folder convention).
  - Standalone: `{Author}/{Book Title}` + optional narrator segment.
  *(Note: Jellyfin's Books library does not document series nesting or native
  multi-file audiobook grouping; single-file `.m4b` or third-party clients like
  Plappa/Volume are required there, so ABS is the layout target.)*

### 5. Media-owned reader seam and RSS category provenance

Keep `packages/parser/` (`solarr-parser`) pure and strictly video-focused.

- Decouple `ClaimCoordinator`, `MediaClaim`, `DecisionPolicy`, `acquisition_*`,
  `rss_sync`, `manual_import`, and `formats.ReleaseContext` from direct
  `solarr_parser.ParsedRelease` / `solarr_parser.parse()` calls via an opaque
  per-owner `ReleaseReader` (TV and Movie share one cached video reader).
- Add optional `categories: tuple[int, ...] = ()` to `solarr_plugin_api.Release`
  and populate it from Newznab/Torznab items.
- Partition RSS and manual-import candidate resolution by **media domain**
  derived directly from each domain's registered modules' `feed_categories`
  (`video`: `2000–2999`, `5000–5999` including anime `5070`; `audiobook`:
  `3030`) rather than strict per-owner sub-ranges—so anime movies in `5070`
  still match `MovieModule`. When **any** category on a release matches a known
  domain, ignore co-occurring unknown/custom categories (e.g., `3000, 3030` or
  `3030, 100013` → `"audiobook"` only). Only when **no** category matches any
  known domain (empty `()` or purely custom e.g. `8010`), ask **every**
  registered media type and rely on each domain's `ReleaseReader` to ignore
  foreign releases.
- Keep existing Sonarr/Radarr-provisioned indexers opted out of audiobook
  category `3030`; request `3030` in feeds only when configured/needed so video
  feeds are not diluted.

### 6. Quality domains, custom format scoping, and compat isolation

- Scope `QualityDefinition`, `QualityRegistry`, and `QualityProfile` by
  `domain: str` (`"video"` shared by `tv` + `movie`; `"audiobook"` for
  audiobooks), with per-domain defaults in `QualityProfileService.effective()`
  and domain validation on profile assignment and bulk edits.
- Keep `quality_profiles.domain` internal in Plan 1; expose it in the native
  API/CLI only once a second domain (`"audiobook"`) exists.
- Filter `project_quality_profile` / compat profile reads by domain so
  non-video profiles never project to or leak into `/sonarr/api/v3` or
  `/radarr/api/v3`.
- Migrate existing empty `CustomFormat.media_kinds` rows to explicit
  `{"movie", "tv"}` and require non-empty `media_kinds` going forward (reusing
  the existing scoping axis rather than adding a parallel domain field on
  formats), updating `frontend/src/features/formats-page.tsx` so formats
  covering all known kinds do not display a spurious restriction badge.
- Audiobook imports regrade quality from probed audio facts (codec, bitrate,
  chapters) since release names frequently omit bitrate.

### 7. Metadata, notifications, and player integration

- Additive contract-v1 updates to `solarr-plugin-api`:
  - Open `MetadataKind` to accept `"audiobook"` while keeping `MOVIE`/`SERIES`.
  - Add typed `MetadataCredit(role, name)` (`author`, `narrator`), `publisher`,
    `release_date`, optional string `position` on `MetadataCollection`, and
    `abridged: bool | None` on `MetadataResult`, plus `authors`, `narrators`,
    and `abridged` on `MetadataCandidate`.
  - Add `SEARCH_KIND_AUDIOBOOK = "audiobook"` and optional `author: str = ""`
    on `IndexerQuery`.
  - Extend `NotificationSubjectKind` so audiobook grabs/imports/upgrades notify.
  - Open `ActivityTarget.kind` in `media_server.py` (with explicit per-kind
    locator rules) for an Audiobookshelf `MediaServer` plugin and conservative
    listening-progress cleanup.
- First built-in audiobook metadata provider: **Audible public catalog API**
  (`api.audible.<region>/1.0/catalog/products`, configurable marketplace region,
  no API key required) for both search and ASIN lookup—avoiding a hard
  dependency on Audnexus (`api.audnex.us`), which its maintainers now consider
  legacy (AudiobookDB, Hardcover, or Open Library can be added as additional
  metadata provider plugins later).

### 8. An optional kind, off by default (added 2026-12-29)

- Audiobooks are a host setting under Settings, General, marked beta and off by
  default, because most people keep films and series only and must not meet a
  third kind in searches, filters and settings. It is a setting and not a build
  flag: many will want it off after the beta as well.
- The descriptor says that a kind is optional; the registry says whether it is on.
  Core asks the registry and never names audiobooks. The API reports `enabled`
  and the web app follows it.
- On gives everything, automatic downloads included. Off lists, searches,
  refreshes and matches nothing of the kind, finishes a download that was already
  sent, and deletes nothing. An upgrade turns it on where the library already
  holds an audiobook.

## Non-goals (cut or deferred from first audiobook release)

- Third-party plugin-defined media types.
- Automatic work merging across distinct audiobook recordings.
- Author-level auto-add / follow subscriptions and multi-book series packs.
- Audiobook quality size limits (ADR-0048 is keyed by compat surface; defer
  native size limits while parameterizing `SIZE_STEP` so audiobooks don't tie).
- Generic cross-kind `target_external_ids` table (keep edition IDs
  audiobook-owned; avoid colliding with `_replace_movie`/`_replace_tv`).
- Jellyfin `AudioBook` cleanup integration (qualify separately against a real
  server after Audiobookshelf ships).
- Readarr/Chaptarr compatibility API surfaces (indexer sync was added later:
  [ADR-0100](../../adr/0100-readarr-indexer-sync.md)).

## Subsystem plan breakdown

Because this design spans multiple independently testable subsystems, it is
split into four sequential implementation plans — ordered so multi-file asset
handling is live *before* audiobook targets can be added or swept for search:

1. **Plan 1 — Foundations:** `docs/superpowers/plans/2026-12-27-audiobook-foundations.md`
   ADRs 0089–0090 (leaving ADR-0081 active until Plan 2), complete internal
   `MediaTypeRegistry` + `LibraryStore` adapter registry, `Release.categories`,
   opaque `ReleaseReader` seam + domain-partitioned RSS/manual-import resolution
   ("Dune" + anime-movie regression tests), internal domain-scoped quality
   registries/profiles + compat isolation, and explicit
   `CustomFormat.media_kinds` migration + frontend `formats-page.tsx` update.
   Zero behavior change for movies and TV.
2. **Plan 2 — Multi-File Asset Lifecycle (Release Gate):**
   ADR-0091 superseding ADR-0081, `item_file_parts` M:N schema & triggers
   (qualified on copied real data), `ContentClassifier` / `ImportUnit`,
   journaled multi-file publication, `ffprobe` cover-art fix + chapters/tags,
   multi-segment target folder naming, manual import, file organization,
   `incomplete` missing-file state, and safe removal/transfer checks—verified
   with synthetic multi-file fixtures before any audiobook target exists.
3. **Plan 3 — Catalog-Only Audiobooks & Manual Import:**
   `solarr-plugin-api` metadata additions, built-in Audible catalog provider,
   book + edition schema/module, ABS-compatible default naming (with
   non-empty-only `{Narrator}` wrapper formatting), an explicit
   search/acquisition opt-out on `MediaTypeDescriptor` so the missing-item
   sweep and RSS sync skip audiobooks until Plan 4 adds matching rules, native
   API/CLI/SDK (exposing profile `domain` now that two domains exist), Add &
   Library browse UI, and manual import of single `.m4b` and multi-file MP3
   directories. **Product milestone:** discover a recording, import a single
   `.m4b` or 40-file MP3 folder, survive restart, and have Audiobookshelf
   recognize it cleanly.
4. **Plan 4 — Audiobook Acquisition, Notifications & Audiobookshelf:**
   Audiobook release parser, edition matching policy + import-time runtime/tag
   verification, probe-based regrading, indexer `3030` search + RSS, automatic
   upgrades, audiobook notifications, and Audiobookshelf `MediaServer` activity
   plugin.

## Would make this a failure

- Valid movies in anime (`5070`) or custom/unknown categories (`8010`) stop
  matching after category partitioning.
- Adding an audiobook titled *Dune* suppresses or misroutes movie RSS grabs.
- An audiobook profile or format leaks onto `/sonarr/api/v3` or `/radarr/api/v3`,
  or existing video formats appear falsely restricted in the web UI.
- An audiobook can be searched/grabbed by the missing-item sweep before
  multi-file import is live.
- A 40-chapter audiobook imports only its largest chapter or leaves mixed parts
  after a crash or upgrade, or two narrations of one book collide on disk.
- A live seeding download for a multi-file audiobook is treated as unused and
  deleted, or deleting one missing chapter wipes ownership of the other 39.
