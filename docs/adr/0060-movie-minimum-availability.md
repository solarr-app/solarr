# ADR-0060: Movie minimum availability gates automatic acquisition

Status: accepted (2026-10-11).
Problem: movies have no minimum availability gate.
Builds on: ADR-0015 (media-type modules), ADR-0055 (search sweep), ADR-0057
(RSS sync), ADR-0026 (target details), ADR-0029 (provider-neutral metadata).

## Problem

RSS sync (ADR-0057) and the monitored sweep (ADR-0055) grab any monitored
movie without a file. A movie that is only in cinemas or merely announced
gets grabbed as soon as a release appears, which on public indexers is a
CAM, a telesync or a fake. Radarr holds such a movie back until it reaches
its `minimumAvailability`; Solarr only echoed the field (`"tba"`/`""`).

## Upstream behavior (verified 2026-10-11)

Radarr `develop` @ `f5ccd1c`:

- `Movies/Movie.cs` `IsAvailable(int delay = 0)`: `TBA` or `Announced` is
  available at once (`DateTime.MinValue`). `InCinemas` with a known
  `InCinemas` date uses that date. Otherwise (and for `Released`) the earlier
  of `PhysicalRelease` and `DigitalRelease`; with neither, `InCinemas + 90
  days`; with no date at all `DateTime.MaxValue`, never available. The
  result is `DateTime.UtcNow >= date + delay`, and the sentinel dates skip
  the delay.
- `Movies/MovieStatusType.cs`: `TBA = 0, Announced = 1, InCinemas = 2,
  Released = 3` (and `Deleted = -1`). The retired `PreDB` was 4.
- `DecisionEngine/Specifications/RssSync/AvailabilitySpecification.cs`:
  accepts when `SearchCriteria.UserInvokedSearch`; otherwise rejects
  (permanently) a movie that is not `IsAvailable(AvailabilityDelay)`. It
  applies to RSS and to searches that are not user-invoked.
- `IndexerSearch/MoviesSearchService.cs`: `MoviesSearchCommand` searches
  `m.Monitored && m.IsAvailable() || userInvokedSearch`. The post-add search
  (`Movies/MovieScannedHandler.cs`, `addOptions.searchForMovie`) pushes it
  with trigger `Unspecified`, so an unavailable movie is not searched. API
  commands are `Manual`, user-invoked, and bypass the gate.
- `Configuration/ConfigService.cs`: `AvailabilityDelay` defaults to 0.
- `Radarr.Api.V3/Movies/MovieResource.cs`: the resource defaults
  `MinimumAvailability = Released`; `ToModel` stores it on POST and PUT, so a
  PUT without the field stores `Released`. `isAvailable` is
  `IsAvailable(AvailabilityDelay)`. The add form defaults to `released`
  (`frontend/src/Store/Actions/addMovieActions.js`).
- `Radarr.Api.V3/Wanted/MissingController.cs` and
  `MovieRepository.MoviesWithoutFilesBuilder`: the missing list filters on
  `monitored` and having no file only. **It lists unavailable movies.**

## Decision

1. **The policy is the movie module's.** `MovieRecord.minimum_availability`
   (`announced`, `in_cinemas`, `released`) is stored on `movie_targets`
   (migration `0033_movie_minimum_availability`, default `released` for
   existing movies). `movie_available()` restates `IsAvailable` over the
   day-precision dates the metadata contract carries; Radarr's midnight-UTC
   instants become "today (UTC) on or after the date".
2. **Core asks through a module hook.** `AvailabilityGatedModule`
   (`media/availability.py`) answers `availability(target, metadata, today)`
   with the stage, the verdict, the module's stage vocabulary and whether
   the provider dates the title at all. A module without the hook is always
   available, so TV is unaffected and no core code names a media kind.
   `AvailabilityGate` (`solarr/availability.py`) supplies the stored
   provider document and the UTC day, and answers the verdict holding a
   target back.
3. **Automatic paths only.** RSS sync leaves out a target the gate holds
   back before it submits anything, so no failed acquisition is recorded;
   the sweep counts it as "not yet available" and drops its backoff, so it
   is searched once it becomes available. The compat post-add search skips
   a movie that is not yet available. Searches a person starts (native
   search, Wanted "search", compat API commands, interactive grabs) are not
   gated, as upstream's `UserInvokedSearch`. The gate sits at those callers,
   not in the shared acquisition judge, which keeps it off manual searches
   without a new flag through `AcquisitionService`. The search that replaces
   a failed download (blocklist and search again) is not gated either: it
   follows a grab the gate, or a person, already let through, so Solarr
   treats it as user-invoked. A held-back title with no release date at all
   is counted apart from one waiting for a known date, in the RSS and sweep
   summaries and on the target page, because the remedy differs: a refresh
   or a lower stage, rather than waiting.
4. **Wanted keeps listing unavailable movies**, as Radarr's missing list
   does.
5. **Surfaces.** Native: `readTarget` carries `availability` (null for a
   module without a policy); `PUT /api/v1/library/{owner}/{key}/availability`
   sets it; the add body takes `minimum_availability`, which discovery
   validates against the kind's stages and commits in the add's own write
   (`KindBinding.availability_adds`); the raw movie route reads and writes
   `minimum_availability`. Compat: the movie
   resource answers `minimumAvailability` and `isAvailable`; POST and PUT
   store it with upstream's defaults; `tba` and the numbers 0–4 are accepted
   and `tba` is stored as `announced`. The Radarr importer reads
   `Movies.MinimumAvailability`; a value it does not name keeps the stored
   choice.
6. A replacement record that states no stage (a refresh, a raw API edit)
   keeps the stored one, as the host does for a series' origin country.
7. **Release dates come from every country.** The TMDB adapter reads the
   preferred country (US, else the first listed); a theatrical (types 2/3),
   digital (4) or physical (5) date that country lacks is the earliest of
   that type in any country. Reading one country left films released only
   elsewhere undated, so `released` never reached them, where Radarr's
   metadata server dates them.

## Alternatives

- **Gate inside `AcquisitionService`'s judge** with a user-invoked flag, as
  upstream does. Rejected for now: every automatic caller already decides
  its scope before starting a search, the judge is shared with manual
  search, and a flag through every start path is a wider change.
- **Hide unavailable movies from Wanted.** Rejected: upstream lists them.
- **A host-wide `AvailabilityDelay` setting.** Deferred: upstream defaults
  it to 0 and nothing has asked for it; `movie_available` takes the delay so
  adding the setting is a settings change only.

## Consequences

- An existing movie migrates to `released`, whatever stage it had in
  Radarr. **Deploy note:** re-running the Radarr import restores each
  movie's stage; otherwise set it per movie. A movie whose provider dates no
  home release waits for its cinema date plus 90 days; one with no dates at
  all is never grabbed automatically until a refresh dates it or a person
  lowers its stage or searches for it.
- Stored metadata documents keep the one-country dates they were read with
  until refreshed; the scheduled catalog refresh treats a movie with no
  release date as due every pass (ADR-0056), so those titles are re-dated
  within its 11-hour fresh window without a backfill.
- RSS and sweep summaries add "N title(s) not yet available" / "N not yet
  available", and "N title(s) with no release date known" / "N with no
  release date known", when a pass held any back.
- The availability verdict uses today's UTC date; a provider's dates are
  regional release dates without a time zone, as in Radarr.
