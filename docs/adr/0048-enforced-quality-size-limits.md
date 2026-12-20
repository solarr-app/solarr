# ADR-0048: Enforced quality size limits

Status: accepted (2026-09-25).
Supersedes: [ADR-0028](0028-compat-profile-and-format-surface.md) Decision 3
("size limits are compat-local state, and the reason is runtime").

## Context

ADR-0028 Decision 3 stored `qualitydefinition` `minSize`/`maxSize`/
`preferredSize` per `(surface, upstream quality id)` in `compat_quality_sizes`
and let nothing in the decision path read them, because no Solarr item had a
runtime to divide by. That premise no longer holds: metadata providers
(ADR-0034) now record `runtime_minutes` for movies, for series (a typical
episode) and for individual episodes, and `TargetMetadataStore` keeps it per
target. A limit Recyclarr writes is still inert, which is the setting that lies
about having an effect ADR-0028 itself warned against.

Upstream behaviour, verified against `AcceptableSizeSpecification` on the
`develop` branches of Sonarr and Radarr (2026-09-25):

- Units are MB per minute of runtime, where one MB is `Megabytes()` =
  1024 × 1024 bytes. The allowed range is `limit × runtime` bytes.
- Boundaries are inclusive: a release is refused only when
  `size < minimum` or `size > maximum`; a release exactly at a bound passes.
- A missing maximum, or a maximum of `0`, is unlimited. A minimum of `0` passes
  everything.
- A release with size `0` (unknown) skips the check and is accepted.
- Sonarr skips the check for specials, sums episode runtimes over every episode
  a release covers (a pack's range is the sum), falls back to the series
  runtime for an episode with none, guesses 45 minutes for a first-season
  release of a series with no runtime, and **refuses** a release whose summed
  runtime is 0 ("unable to validate size until it is available").
- Radarr uses the movie runtime and, when it is 0, **guesses** 110 minutes.
- Upstream's defaults apply on an untouched install; what `GET
  qualitydefinition` answers is what is enforced.
- Interactive search shows the refusal and still lets a person grab the release.

## Decision

### 1. One native size gate, applied after the profile accepts

`solarr.sizes` owns the pure rule: a `SizeLimit` (minimum and optional maximum
in MB/min) applied to a release size and a runtime in minutes, answering a
refusal, a pass, or "not checked" with the reason. `AcquisitionService._judge`
runs it once per candidate after `DecisionPolicy.assess` accepts, so automatic
search, wanted/upgrade search operations and the manual candidate list share
one verdict. A size refusal is an ordinary profile refusal: the candidate stays
`grabbable`, and a manual grab of it is the explicit override, recorded as
"grabbed over the profile: <reason>" exactly as other profile refusals are
(ADR-0035). The gate never refuses a release the claim already refused and
never outranks a profile refusal; the first failing gate is the reason given.

Refusal text states the actual size, the limit in bytes and the runtime it was
computed for, e.g. `size 9.3 GiB is above the 7.6 GiB maximum for WEBDL-1080p
(60 min at 130 MB/min)`. An accepted release whose size could not be checked
says so (`; size not checked: runtime unknown`), so an explanation never
implies a check that did not happen. A quality with limits disabled (minimum 0,
no maximum) adds nothing, preserving the previous behaviour and text.

Preferred size stays stored and round-tripped but does not rank releases; that
is a separate scoring decision outside this one. (Superseded by the preferred-size
amendment below: it now ranks releases as upstream does.)

### 2. Runtime is a media-module fact; unknown runtime is "not checked"

Each media module answers `runtime_minutes(items, metadata)`: the movie module
returns the movie's runtime; the TV module sums, per requested episode, the
episode's runtime or else the series runtime, so a season pack's range is the
sum over its episodes. Core never branches on the media type.

Missing runtime is **not checked**, on both media types. This is a deliberate
divergence from both upstreams, which disagree with each other: Sonarr's
refusal would make every configured TV limit block acquisition for a series
added without a metadata provider (which Solarr supports), and Radarr's
110-minute and Sonarr's 45-minute guesses invent a runtime, which ADR-0026
Decision 2 declines to do. A pack in which any requested episode lacks both an
episode and a series runtime is also not checked, rather than being judged
against a partial sum that would make the maximum falsely tight. Specials
(season 0) are not checked, matching Sonarr. An unknown or zero release size is
not checked, matching both.

### 3. The compat table is the durable native policy, per media kind

`compat_quality_sizes` remains the storage and becomes the native policy's
home; no migration is needed and every stored value is kept verbatim. The
native policy is keyed by media kind and native quality definition; the
composition root binds kind `tv` to the `sonarr` rows and kind `movie` to the
`radarr` rows, translated through `compat.qualities.quality_ids`, so each
upstream application keeps its own numbering and defaults (ADR-0028's reason
for per-surface rows). A native definition the kind's table has no row for
(for example `cam` on TV) has no limit. A surface row with no native definition
(Radarr's `DVD-R`) stays compat-only and can never match a parsed release.

The effective limit is the stored row or, when none was ever written, the
captured upstream default — the same value `GET qualitydefinition` answers. The
compat read and the enforced policy therefore never disagree. **Upgrade
consequence:** a host that never configured sizes starts enforcing upstream's
default limits for releases whose runtime is known, exactly as a stock
Sonarr/Radarr does; a limit Recyclarr wrote earlier starts constraining
acquisition. Setting a minimum of 0 and no maximum disables a quality's limit.

### 4. Native API and compat contract

`GET /api/v1/quality-sizes` lists, per media kind and native definition, the
effective `minimum` and `maximum` (null means unlimited) and whether the row is
`configured` or the upstream default. `PUT /api/v1/quality-sizes` takes a list
of `{kind, definition, minimum, maximum}` and answers the updated list. It
refuses unknown kinds/definitions, a definition the kind's table cannot hold,
negative values and a maximum below the minimum (422), validating every entry
before storing any. It keeps the row's preferred size (stored or default),
clamped into the new range when the range moved past it, so a compat
`preferredSize` answer changes only when it would otherwise fall outside the
limits. A `maximum` of 0 is accepted only with a minimum of 0 — the same rule
the compat write and the stored row already applied — and, like upstream,
means unlimited.

Amendment (2026-10-18): `DELETE /api/v1/quality-sizes/{kind}/{definition}`
forgets that row's stored limits (settings.manage), so the native read reports
it unconfigured and both it and the compat read answer the captured default
again. It answers the updated list like the PUT; resetting a row that holds its
default already succeeds unchanged, and an unknown kind or definition is 404.
Definition ids are slugs, so the path never needs an encoded `/`. Each row of
the native list (GET, PUT and DELETE answers) also states its captured
default as `default_minimum`/`default_maximum`, so a client can tell a row
stored at the default (`configured` but unchanged, as after a full Recyclarr
sync) from one changed away from it, and can name what a reset returns to.
The web UI confirms a reset of a stored row, naming that default, because it
forgets values the person set (DESIGN.md).

Amendment (2026-10-18): `DELETE /api/v1/quality-sizes` forgets every
stored row of every media kind in one transaction (settings.manage) and answers
the updated list, so a *Reset all to defaults* is never left half done the way
a loop of per-row DELETEs could be. It covers the whole native table rather
than one kind: the page offers one reset for everything it shows, and a per-kind
reset can be added as a query parameter if a need appears. Only rows a native
definition maps to are forgotten; a compat-only row (Radarr's `DVD-R`) is not
the native table's, so it keeps what a compat client stored. Resetting a table
already at its defaults succeeds unchanged. The web UI confirms it in the
critical tone, offers it only while something is stored, and drops held edits
once it succeeds.

Amendment (2026-10-18): **preferred size ranks accepted releases, as
upstream's does.** Verified against `DownloadDecisionComparer.CompareSize` on
`develop`: Sonarr at commit `c0e8597189fa14c238f76d9d6377c8e7f549aff8`
("Fixed: Preferred size comparison for multi-episode release", 2026-08-29) and
Radarr at `405ae77070754b55dd842c9d053da2a134cfb426` (last change to the file,
2025-02-01), with the `Round` extension in `src/NzbDrone.Core/Fluent.cs` of
both; read 2026-10-18. The rule:

- Size is the **last** comparer, after quality (and revision), custom-format
  score, protocol, (Sonarr) episode count and number, indexer priority,
  (Radarr) indexer flags, torrent peers / usenet age. It never refuses.
- With a preferred size and a runtime above 0, a release's key is
  `-|Round(size − runtime × Megabytes(preferred), 200 MB)|`: closest to the
  target wins. With no preferred size (null, "unlimited") or no runtime, the
  key is `Round(size, 200 MB)`: the largest wins. Higher key ranks first.
- `Round(n, level)` truncates toward zero to a multiple of `level`
  (`Floor` for n ≥ 0, `Ceiling` below), so releases within one 200 MB step
  tie; `Megabytes(double)` is `Convert.ToInt64(x × 1024 × 1024)` (round half
  to even), applied per minute before multiplying by the runtime, the same
  conversion the size gate uses. A preference of 0 is a value (`HasValue`):
  the smallest release wins. Min/max play no part in the ranking.
- Runtime: Radarr uses the movie's runtime. Sonarr `develop` sums episode
  runtimes over the release, each falling back to the series runtime (the
  2026-08-29 fix); Sonarr `main` used the series runtime alone. Solarr asks the
  media module's `runtime_minutes` (Decision 2), which already sums with the
  series fallback; where it answers unknown (a pack missing both), the
  largest wins, as upstream does with a runtime of 0.
- Where the number lives: Radarr and Sonarr `main` read the quality
  definition's `PreferredSize`; Sonarr `develop` reads it from the quality
  profile item instead. Solarr keeps it per media kind and quality in the
  existing table (Decision 3), which is what compat `qualitydefinition`
  answers, so a Recyclarr-written preference is the one that ranks.

`solarr.sizes.size_rank` is that key; `AcquisitionService` stores it on each
accepted release and `_ordered` uses it in place of the raw size as the last
key, after the profile ordering, the media module's preference and seeders
(those earlier keys are unchanged by this amendment; ADR-0022 then aligned them
with upstream's full chain, recorded in ADR-0022 Decision 3). It reads the effective
row, so an untouched host ranks by upstream's default preferences (95 MB/min
for most qualities) exactly as a stock install does — an upgrade consequence
like Decision 3's: where releases tie on everything else, the one nearest the
preference is now chosen rather than the largest.

The native list states `preferred` and `default_preferred` (null prefers the
largest). `PUT /api/v1/quality-sizes` accepts an optional `preferred`: stated,
it is stored as given (null included) and must lie within the entry's range
(422 otherwise); omitted, the row keeps its preference clamped into the new
range, as before. A reset forgets it with the rest of the row. The web UI shows
it as the slider's middle thumb.

The compat surfaces are unchanged: `GET qualitydefinition` answers stored or
default values exactly as before, and `PUT qualitydefinition/update` keeps its
202 snapshot quirk (ADR-0028 Decision 4). A native write is visible to the next
compat read and a compat write to the next native read and the next decision.

## Alternatives

- **A new native table keyed by `(kind, definition)` with a backfill
  migration.** Cleaner names, but it duplicates state the compat surface must
  still answer per upstream quality id (including rows with no native
  definition), and it would need a second default source. Rejected.
- **Enforce only explicitly configured rows.** Avoids an upgrade behaviour
  change, but the compat read would keep answering defaults that are not
  enforced, which is the lie this ADR removes, and it diverges from a stock
  upstream install. Rejected; the upgrade consequence is documented instead.
- **Mirror Sonarr's refusal / Radarr's guess for unknown runtime.** Rejected
  for the reasons in Decision 2.
- **Put the gate inside `DecisionPolicy`.** It would need runtime and limits in
  every policy construction, including present-file grading where they have no
  meaning. The acquisition-side hook is smaller and shared by every caller.

## Consequences

- Recyclarr/TRaSH quality sizes now constrain automatic acquisition and are
  explained in manual results.
- Targets without runtime metadata behave as before, with an explicit "not
  checked" note on accepted results.
- Preferred size ranks otherwise equal releases (preferred-size amendment) without a
  storage change.
