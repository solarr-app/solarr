# ADR-0090: opaque ReleaseReader seam, domain RSS partitioning, and quality domains

- Status: accepted
- Date: 2026-12-27
- Scope: release parsing boundary, `Release.categories`, domain-level RSS and
  manual-import routing, domain-scoped qualities/profiles, `CustomFormat.media_kinds`,
  and `SIZE_STEP`
- Amends: [ADR-0028](0028-compat-profile-and-format-surface.md) (custom formats
  require explicit `media_kinds` rather than empty-means-all) and
  [ADR-0048](0048-enforced-quality-size-limits.md) (per-domain `SIZE_STEP` for
  size ranking)
- Amended by: [ADR-0095](0095-audiobook-names-in-the-parser.md): `solarr-parser`
  reads audiobook names in a module of its own (section 1)
- Builds on: [ADR-0010](0010-release-interpretation-candidates.md),
  [ADR-0011](0011-target-scoped-parser-context.md),
  [ADR-0015](0015-target-local-media-claims.md),
  [ADR-0022](0022-phase-1d-decision-policy.md),
  [ADR-0057](0057-rss-sync.md)

## Context

Solarr's core engine previously called `solarr_parser.parse()` and inspected
`ParsedRelease` fields directly in `ClaimCoordinator`, `MediaClaim`,
`DecisionPolicy`, `acquisition_*`, `rss_sync`, `manual_import`, and
`formats.ReleaseContext`. Quality registries and profiles were also implicitly
single-domain (video), `CustomFormat.media_kinds` used an empty string/set to
mean "every kind", and `size_rank` used one global 200 MB step.

Teaching `solarr-parser` about audiobooks, audio bitrates, or narrator tags
would bloat a pure video release parser with unrelated grammar, while letting
empty `media_kinds` or a single quality table span video and audiobooks would
silently expose existing video custom formats and quality profiles to
audiobooks and leak audiobook configuration onto `/sonarr/api/v3` and
`/radarr/api/v3`.

## Decision

### 1. Keep `solarr-parser` pure and video-only behind an opaque `ReleaseReader` seam

`packages/parser/` (`solarr-parser`) remains pure, zero-dependency, and strictly
video-focused.

> Amended by ADR-0095: `solarr_parser.audiobook_parser` reads audiobook names. The video
> API and the seam below are unchanged.

Core components—`ClaimCoordinator`, `MediaClaim`, `DecisionPolicy`,
`acquisition_*`, `rss_sync`, `manual_import`, and `formats.ReleaseContext`—are
decoupled from direct `solarr_parser.ParsedRelease` and `solarr_parser.parse()`
calls through an opaque per-owner `ReleaseReader` protocol (`ReleaseReader` /
`ReleaseReading`). `tv` and `movie` share one cached `VideoReleaseReader` so
existing video parsing behavior and caching are unchanged, while non-video
media types supply their own reader without touching `solarr-parser`.
(`manual_import._title_reading` remains video-scoped until Plan 2/3 adds
media-owned content classification and audiobook manual import.)

### 2. Carry `Release.categories` and partition RSS/manual import by media domain

`solarr_plugin_api.Release` gains an optional `categories: tuple[int, ...] = ()`
field (contract version 1, backward-compatible default), populated from Newznab
and Torznab `<category>` / `<newznab:attr name="category">` elements while
ignoring malformed non-integer labels so feed reads never fail.

RSS sync and manual-import candidate resolution partition by **media domain**
rather than strict per-owner category sub-ranges, deriving each domain's
category set directly from its registered modules' `feed_categories` (with no
duplicate hardcoded table):

- Known `video` categories (`2000–2999`, `5000–5999`, including anime `5070`)
  route to video owners (`tv`, `movie`), so anime movies in `5070` continue to
  match `MovieModule`.
- Known `audiobook` categories (`3030`) route to audiobook owners.
- When **any** category on a release matches a known domain, co-occurring
  unknown or custom categories are ignored (for example, `3000, 3030` or
  `3030, 100013` routes to `audiobook` only).
- **Only** when **no** category on the release matches any known domain—such as
  empty `categories` (`()`) or purely unknown/custom categories (for example
  `8010`)—does core ask **every** registered media type, relying on each
  domain's `ReleaseReader` and target-local claim rules to ignore foreign
  releases.

Existing Sonarr/Radarr-provisioned indexers stay opted out of audiobook category
`3030`; `3030` is requested in feeds only when configured or needed so video
feeds are not diluted.

### 3. Scope quality definitions, registries, and profiles by domain with compat isolation

`QualityDefinition`, `QualityRegistry`, and `QualityProfile` are scoped by
`domain: str` (`"video"` shared by `tv` and `movie`; `"audiobook"` for
audiobooks):

- `QualityProfileService.effective()` resolves defaults per domain, and profile
  assignment and bulk edits validate that the profile's domain matches the
  target owner's quality domain.
- `quality_profiles.domain` stays internal while `"video"` is the only live
  domain, and is exposed in the native API and CLI only once a second domain
  (`"audiobook"`) exists.
- Compatibility projections (`project_quality_profile` and `/sonarr/api/v3` /
  `/radarr/api/v3` profile reads) filter by domain so non-video profiles never
  allocate `compat_resource_ids` or leak onto Sonarr or Radarr compatibility
  surfaces.

### 4. Require explicit `CustomFormat.media_kinds`

Reusing `CustomFormat.media_kinds` (rather than adding a separate domain column
on custom formats) keeps one scoping axis while protecting new media kinds from
inheriting video-only rules:

- Existing empty `CustomFormat.media_kinds` rows (`""`) are migrated to
  `"movie,tv"` (`{"movie", "tv"}`), and non-empty `media_kinds` is required on
  creation and replacement going forward.
- Compatibility updates and deletes on Sonarr/Radarr preserve any non-video
  kinds attached to a shared format.
- `frontend/src/features/formats-page.tsx` treats a format covering every known
  media kind as unrestricted in display rather than showing a spurious
  restriction badge.

Amends the 2026-11-28 custom-format scoping amendment of
[ADR-0028](0028-compat-profile-and-format-surface.md), which previously used an
empty set to mean every kind.

### 5. Parameterize `SIZE_STEP` per quality domain

`solarr.sizes.size_rank` accepts a per-domain `SIZE_STEP` (keeping 200 MB for
`"video"` per [ADR-0048](0048-enforced-quality-size-limits.md)), so audiobook
releases—whose sizes differ by tens of megabytes rather than hundreds—do not
all tie within a single 200 MB bucket. Full audiobook quality size limits remain
deferred from the initial audiobook release.

## Alternatives considered

1. **Extend `solarr-parser` to parse audiobooks.** Rejected because
   `solarr-parser` is an independently consumable, pure video release parser
   with language-neutral video corpus fixtures; adding audiobook grammar and
   audio-tag rules would couple two unrelated grammars.
2. **Route RSS strictly per owner (e.g. `2000` only to movies, `5000` only to TV).**
   Rejected because anime movies posted in `5070` or releases in custom tracker
   categories (`8010`) would stop matching `MovieModule`. Domain partitioning
   with an all-owners fallback on unknown/empty categories preserves existing
   movie/TV routing while isolating `3030` audiobook feeds.
3. **Keep `CustomFormat.media_kinds == ""` meaning "all kinds".** Rejected
   because introducing `"audiobook"` would silently apply every legacy TRaSH
   video custom format (and its negative scores) to audiobooks. Migrating
   existing empty rows to `"movie,tv"` preserves video behavior without
   polluting new domains.
4. **Add a separate `domain` column to `CustomFormat` alongside `media_kinds`.**
   Rejected as redundant: `media_kinds` already exists and can target any subset
   of registered owners directly.

## Consequences

- `solarr-parser` stays zero-dependency and strictly video-focused; core
  never calls `solarr_parser.parse()` directly. (Amended by ADR-0095: it also has a
  separate audiobook module.)
- Adding an audiobook titled *Dune* cannot suppress or misroute a *Dune* movie
  RSS grab, and movies in `5070` or custom/empty categories still match.
- Non-video quality profiles and custom formats are isolated from
  `/sonarr/api/v3` and `/radarr/api/v3` and cannot be assigned to movie/TV
  targets.
- Existing video custom formats stay scoped to `movie` and `tv` without visual
  noise in the web UI.
