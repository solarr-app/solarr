# ADR-0080: Scene numbering from TheXEM

Status: accepted (2026-12-18).
Scope: scene numbering, second slice (automatic scene numbering from TheXEM, provenance,
extrapolation, settings toggle and Sonarr import carry-over).
Builds on: ADR-0077 (per-episode scene numbering), ADR-0056 (catalog refresh),
ADR-0076 (one transaction per host write).

## Problem

ADR-0077 built matching, searches, storage, compatibility projection, CLI and a
web editor for per-episode scene numbering, but left a person to enter every
episode by hand. In practice a person does not know how release groups map a
split anime season onto TVDB without consulting TheXEM, so the capability sat
unused until an automated source filled it in.

At the same time, TheXEM (`thexem.info`) is a small, keyless, community-run
HTTP service behind Cloudflare with no commercial SLA or project proxy in front
of it: hammering it on startup or every refresh triggers `403`/`429` blocks,
and an outage must never break metadata refresh or wipe held mappings.

## Decision

1. **On by default, with a host-level toggle.** Automatic scene numbering from
   TheXEM is enabled by default, matching upstream Sonarr so anime and
   split-season series work without hidden setup. Administrators can disable it
   via `PUT /api/v1/settings/scene-numbering`, `solarr settings
   set-scene-numbering`, or Settings → Metadata sources (stored in
   `host_settings` under `scene_numbering.thexem_enabled`; unsaved reads as
   `true`). Disabling it stops all requests to TheXEM and leaves held scene
   numbers untouched.
2. **Polite direct client with cached `havemap` gating and back-off.**
   `solarr.scene_numbering.TheXemClient` talks directly to `https://thexem.info`
   with a `Solarr/<version>` `User-Agent`, a 10 s timeout and a 5 MiB body cap.
   Every per-series lookup (`/map/all?id={tvdb_id}&origin=tvdb`) is gated behind
   a cached `/map/havemap?origin=tvdb` set (12-hour TTL, matching
   `catalog.refresh`). Series absent from `havemap` trigger zero per-series
   requests. Failed requests (network errors, non-200 HTTP, or
   `result != "success"`) trigger exponential back-off (15 min up to 6 hours)
   and never clear cached or stored mappings. No startup sweep runs; TheXEM is
   consulted only during `add_series` and `refresh_series` (scheduled or
   manual). TheXEM is credited on System → Status, `README.md` and `NOTICE`.
3. **TVDB-catalog guard.** TheXEM's `origin=tvdb` maps TVDB episode numbers to
   scene numbers. Solarr applies TheXEM mappings only when a series has a
   `tvdb_id` **and** `catalog_numbering(record) == "tvdb"` (ADR-0056 Decision
   9). Series numbered by a foreign provider such as TVmaze are skipped so
   incompatible episode layouts are never scrambled.
4. **Mapping, extrapolation and minimal stored set.**
   - Each entry in `/map/all` maps `tvdb` (and `tvdb_2`, when present, for two
     TVDB episodes released as one scene file) to `scene` (falling back to
     `scene_2` only if `scene` is absent). Negative sentinel numbers and empty
     `(0, 0)` placeholders are ignored; `absolute <= 0` is stored as `None`.
   - When at least one episode of a series matches TheXEM directly, unmapped
     non-special episodes (`season > 0`) are extrapolated as in upstream
     Sonarr's `XemService`:
     - Within a mapped TVDB season, episodes after the last directly-mapped
       episode inherit its scene season and advance `scene_number` (and
       `scene_absolute`, when present) by the episode-number delta.
     - In a TVDB season strictly after the highest directly-mapped TVDB season,
       episodes advance `scene_season` by the season delta, keep their episode
       number, and shift `scene_absolute` when both absolute anchors are known.
     - Extrapolated pairs that collide with a directly-mapped scene
       `(season, number)` are skipped. Extrapolated entries carry
       `unverified = True`, which compat exposes as
       `unverifiedSceneNumbering: true`.
   - If no mapped or extrapolated episode differs from TVDB, nothing is stored
     (so series present on TheXEM only for AniDB mappings keep
     `useSceneNumbering: false`). Otherwise Solarr stores every mapped or
     extrapolated episode that differs from TVDB **or** shares a scene locator
     with a differing episode. That preserves 2-to-1 double-episode merges and
     keeps `_SceneIndex` exact while avoiding hundreds of redundant no-op rows.
5. **Provenance, manual override preservation and outage safety.**
   `SceneNumber` gains `source: Literal["manual", "thexem"] = "manual"` and
   `unverified: bool = False`. Migration `0055_tv_scene_number_source` adds
   nullable `scene_source` (backfilling existing scene rows to `'manual'`) and
   `scene_unverified` (default `false`) to `tv_episodes`.
   - Add and refresh fetch TheXEM **outside** `WriteCoordinator._lock` and
     merge under it. A TheXEM outage, HTTP error or disabled setting returns
     `None` and leaves all held scene numbers untouched without failing the add
     or refresh.
   - A healthy lookup keeps every `manual` entry for surviving episodes and
     replaces only `thexem` entries for episodes that have no `manual` entry.
     If a healthy `havemap` no longer lists the series (or its map has no
     differences), stale `thexem` entries are cleared while `manual` entries
     stay.
   - `PUT /api/v1/series/{key}/scene-numbers` accepts an optional `source` per
     row. Omitting it or passing `"manual"` stores `"manual"`
     (`unverified = False`). Passing `"thexem"` keeps `"thexem"` (and its held
     `unverified` flag) only when the row matches the series' currently stored
     `"thexem"` entry verbatim; any edit or addition becomes `"manual"`. Editing
     one row in the web UI therefore never freezes the remaining TheXEM rows,
     and removing a manual row lets the next refresh restore TheXEM's value.
6. **Sonarr database import carry-over.** `UpstreamImporter` reads
   `SceneSeasonNumber`, `SceneEpisodeNumber`, `SceneAbsoluteEpisodeNumber` and
   `UnverifiedSceneNumbering` from Sonarr's `Episodes` table and stores the
   differing/colliding entries with `source = "thexem"`, so migrated anime work
   immediately without waiting for their first refresh and stay refreshable.
7. **Native API, CLI and UI.** `SceneNumberResponse` exposes `source` and
   `unverified`. The title page's Scene numbering disclosure states where the
   numbers came from (TheXEM, Manual, or both) and marks per-row provenance
   including extrapolated (`unverified`) rows.

## Alternatives considered

- **Expose TheXEM as a metadata plugin in `solarr-plugin-api`.** TheXEM is a
  single, TV-only, keyless numbering augmentation service tightly coupled to
  TVDB episode rows. Putting it behind a clean internal protocol keeps tests
  injectable (`create_app(..., scene_numbering_fetch=...)`) without committing
  the public plugin contract prematurely.
- **Opt-in by default.** Hides a safeguard against silent wrong-episode grabs;
  with `havemap` gating, default-on costs at most two small requests per day
  for libraries with no mapped shows, while the toggle still lets offline or
  privacy-strict operators opt out.
- **Store every identity-mapped episode from TheXEM.** Adds hundreds of no-op
  rows for long-running shows and triggers `useSceneNumbering: true` on shows
  only mapped for AniDB. Storing differing entries plus any identity entry
  colliding with a differing locator is behaviorally equivalent in
  `_SceneIndex` and keeps the editor legible.
- **Include `/map/allNames` scene-season aliases in this slice.** Alias scene
  seasons are tracked separately; keeping this slice focused on per-episode
  scene numbering delivers the primary anime numbering win cleanly first.

## Consequences

- Anime and split-season series added from or imported with TVDB numbering gain
  scene numbering automatically on add and refresh, including airing-season
  extrapolation.
- Existing manual entries are backfilled as `manual` and preserved across
  refreshes and outages.
- Compat `unverifiedSceneNumbering` now reflects extrapolated entries instead
  of always returning `false`.
- Series-level scene aliases with distinct scene seasons were left out,
  delivered 2026-12-19 as `TitleAlias.scene_season` (ADR-0077 amendment).
  They come from a person or a Sonarr import; TheXEM's `/map/allNames` is
  still not read.
