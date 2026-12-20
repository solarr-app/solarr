# ADR-0026: what a compatibility library read may answer

- Status: accepted
- Date: 2026-08-22
- Scope: how `GET /{surface}/api/v3/series`, `/episode`, `/movie`, and
  `/rootfolder` answer from the native library, and what happens to the fields
  upstream fills from metadata providers that Solarr does not have
- Builds on: ADRs 0015 (target-local claims), 0016 (library records), 0018
  (compat surfaces are inbound transports), 0022 (importer translation), 0025
  (surface-scoped id projection)
- Required by: PLAN §5 Phase 2 slice 2.3

## Context

The slice 2.0 capture recorded what a real Sonarr and Radarr answer for the
library reads Overseerr and Bazarr perform. Those answers are dense with
metadata: `overview`, `images` with `MediaCover` URLs and `lastWrite` stamps,
`ratings` per source, `genres`, `keywords`, `certification`, `network`,
`airTime`, `runtime`, `status`, `firstAired`, `popularity`, `collection`, and —
on Radarr — thirteen `alternateTitles` each with its own id. Upstream has all of
it because upstream refreshes every library record from TVDB or TMDB and stores
the result.

Solarr's native library stores almost none of it. `tv_targets` holds a title, a
preferred interpretation shape, and season-carrying aliases; `movie_targets`
adds a year, a TMDB id, and an IMDB id; `tv_episodes` holds a season, a number,
an air date, and a daily part. There is no external id for a TV target at all,
no path, no monitored flag, no added timestamp, and no root folder record —
`--library-root` is one process-level configuration path, not an addressable
collection. `item_files` is the only on-disk truth.

That gap is not evenly distributed, and treating it as one gap is what makes
this decision necessary. Some of those fields are how the ecosystem *identifies*
a library record: Overseerr correlates its own TMDB and TVDB knowledge to our
library by `tvdbId` and `tmdbId`, and Bazarr needs a `path` to find the video
file it will write a subtitle next to. Solarr not storing those is a hole in the
native model, and the 2.0 capture is the evidence that closes it. The rest are
presentation: nothing in the capture shows a tool branching on `popularity` or
`certification`, and Solarr inventing values for them would be a lie told in a
format that is hard to detect later.

The contract harness makes the choice explicit rather than optional. Every field
of every recorded body is diffed (`tests/compat_replay.py` `_diff_mapping`), a
declared tolerance carries a written reason and fails once nothing needs it, and
an absent key is a different delta kind from a wrong value.

## Decision

### 1. Identification and location become native concepts

The library gains what the ecosystem uses to identify and locate a record, and
it gains it natively — as fields of the native model, exposed by the native API
and CLI, populated by the importers — not as a compat-side sidecar:

- external ids for TV targets (TVDB, TMDB, IMDB), alongside the movie ids that
  already exist
- the on-disk path of each library target, and a persisted root folder record
  the targets sit under
- monitored state, per target and per item
- an added timestamp per target

These are not compatibility artifacts. A native client asking which series this
is, or where it lives on disk, deserves an answer for the same reason Overseerr
does; the importers already read `TvdbId` and `RootPath` from upstream databases
and currently discard both.

> Amended 2026-10-17: a root folder is addressed by its path. The
> record began as `(key, path)` with a user-chosen key that the web UI showed
> as its "Name", although every stored reference pointed at it and it could
> never change. People think of the directory, so the path is now the key:
> stored without surrounding whitespace or a trailing `/` (the filesystem root
> keeps its one separator) and unique. `name` is an optional label shown beside
> the path wherever a folder is chosen, and the path alone when there is none;
> it can be changed or cleared at any time because nothing references it. The
> native API addresses one folder as `/api/v1/root-folders/{path}` (raw or
> percent-encoded separators), adds `PUT` there to rename, and `root_folder`
> fields on targets and adds carry the path. The CLI takes
> `root-folder add|show|remove|rename PATH [--name NAME]`. Imported folders are
> unnamed. Migration `0042_root_folder_path_keys` keeps the `folder_key`
> column (the foreign key target of `target_details.root_folder_key`) equal to
> the path, gives every existing folder its old key as its name, and moves
> every stored reference in one transaction — target details,
> file-organization manifests, both `rootfolder` compat projections and
> `root-folder` import mappings — so the integer ids Sonarr and Radarr clients
> hold keep naming the same folders. A stored path is normalized unless that
> spelling is already another folder's; then it is kept as stored.

> Amended 2026-12-03: adding a root folder, over the native API or the
> host's CLI, requires a full path to a folder the host can write in, as
> upstream's `RootFolderService.Add` does, and the refusal says which is wrong.
> It is proved by creating an unnamed temporary file. Folders a migration
> carries over are adopted as they are, since their disks may not be mounted
> here yet; health reports them.

### 2. Presentation metadata stays absent, and says so

`overview`, `images`, `ratings`, `genres`, `keywords`, `certification`,
`network`, `airTime`, `runtime`, `status`/`ended`, `firstAired`/`lastAired`,
`seriesType`, `originalLanguage`, `website`, `studio`, `popularity`,
`collection`, and Radarr's per-title `alternateTitles` ids are not stored, not
derived, and not guessed. They arrive with the metadata provider that fetches
them — the same builtin slice 2.4 needs for `movie/lookup` — or they do not
arrive.

Rejected: inventing plausible values. A fabricated `runtime` or a made-up
`ratings.value` is indistinguishable from a real one downstream, so the first
consumer to trust it is misled by us and not by a gap. The whole point of the
recorded-traffic harness is that we know exactly what we are not answering.

### 3. The key set is upstream's; the values are ours and may be empty

A compat resource answers **every key the recorded upstream answer carries**,
with a truthful empty value where Decision 2 leaves us nothing to say: `""` for
absent text, `[]` for absent collections, `0`/`false` for absent numbers and
flags, and upstream's own zero-shaped object where it nests one.

Omitting the key instead would be equally honest and worse in practice. Every
recorded consumer indexes into these bodies, and a missing key fails in the
consumer rather than at our boundary — the failure mode this whole phase exists
to avoid. Matching the key set also keeps the harness honest in the direction
that matters: a missing key and a wrong value are different delta kinds, and
holding the key set fixed means the remaining deltas are exactly the fields
Decision 2 names, one tolerance each, and nothing hides behind a structural
difference.

An empty value is never a claim. `"overview": ""` says Solarr has no synopsis,
not that the series has none.

### 4. Reads project stored state and compute nothing they cannot derive

`seasons[]` and both `statistics` blocks are derived from the target's own items
and their `item_files` rows: episode counts from the expanded items, file counts
and sizes from the files that exist. `sortTitle`, `cleanTitle`, and `titleSlug`
are derived from the stored title by documented rules. A read performs no live
metadata call, allocates no id (ADR-0025 Decision 4), and writes nothing.

### 5. The harness replays against a seeded library

The contract test seeds a native library equivalent to the library the capture
recorded — the same series with its episodes, the same movies, the same root
folders — and allocates their compat ids on the write path so the projection
hands out the integers the recorded traffic refers to (`series` 1, `seriesId=1`,
`movie` 1 and 2). An empty library cannot exercise a read projection: it answers
`[]`, the diff reports one length delta, and every field mapping underneath goes
unverified.

The same seeding requirement applies to `docker/compat-verify`, which today
starts an empty Solarr. Its 2.3 acceptance — Overseerr showing the library,
Bazarr enumerating it — is unmeetable without content, and the seeding must go
through the ordinary native write path, never by writing rows behind the host.

### 6. A root folder reaches a surface through what is stored in it

Solarr keeps one set of root folders; the two applications the surfaces mirror
keep separate ones, and the capture is unambiguous about it — Sonarr answered
`/tv` alone and Radarr `/movies` alone, each as id 1. So a root folder is
projected onto a surface when a target that surface addresses is recorded under
it, in that write's own transaction, rather than onto both surfaces when the
folder is created. Which surface that is comes from the projections the target
already has, the same way `project_item_file` decides a file's resource, so no
core path asks what kind of thing the target is.

A folder nothing is stored under therefore reaches neither surface, and a
target that moves out of a folder does not retire it — another target may still
be there, and an id that came back later as a different directory is worse than
one listed a while longer.

Quality profiles go the other way and are projected onto both surfaces when
stored, because every library row on either surface carries a
`qualityProfileId` and it names the same object whichever surface is asking.
The consequence is that a profile has to be *stored* to have an id at all: the
built-in default is a value, not a record, so a host that has never written a
profile answers upstream's no-such-profile sentinel for its whole library.

## Consequences

- The tolerance list grows by one entry per field Decision 2 names, each with a
  reason of the same form. That list is the readable inventory of what Solarr
  does not yet know about its own library, and it shrinks when the metadata
  provider lands rather than being quietly forgotten.
- The metadata provider slice inherits a well-defined job: fill the fields the
  tolerances name, and delete the tolerances it fills.
- A media-type module owns its own new fields. External ids and monitored state
  reach core as opaque target and item attributes; no core read branches on
  media kind to assemble them.
- `docs/compat-scope-capture.md` assigns `rootfolder` to slice 2.2 while the
  harness records it as owed to 2.3. The harness is right — 2.2 mounted the
  route and answered it empty because root folders had no native record. This
  ADR is where that discrepancy is resolved; the capture document's slice table
  is corrected to match.
- Editions stay invisible on the Radarr surface (ADR-0025 Decision 3), so a
  multi-edition work answers as one movie whose file state is the union of its
  edition items'.

## Alternatives considered

**Answer only the fields we have, omit the rest.** Smallest change, and it
pushes the failure into Overseerr's and Bazarr's code where we cannot see it.
Rejected by Decision 3.

**Store a metadata document per target now, populated by the importers from the
upstream database.** Tempting — an imported library really does carry
`Overview`, `Runtime`, and `Images` in the Sonarr database we read. Rejected for
this slice: it makes an imported library answer richly and a natively created
one answer emptily, so the compat surface's behaviour would depend on the
library's provenance. The metadata provider should be the one source, and the
importer should feed it when it exists.

**Fabricate deterministic placeholders** (a runtime of 0, a poster URL that
404s). Rejected: a 404ing `MediaCover` URL is a bug report from a user who
believes the image exists, which is worse than no image.
