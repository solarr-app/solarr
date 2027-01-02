# ADR-0070: Probed media facts

Status: accepted (2026-10-25).
Builds on: ADR-0026 (compat library reads), ADR-0049 (diagnostics and health
checks), ADR-0055 (scheduled host tasks).

## Problem

Solarr knows a file only by its name and size. It cannot say which codec,
resolution or HDR format a file has, which audio languages it carries or which
subtitles are embedded in it. The compat `episodeFile.mediaInfo` and
`movieFile.mediaInfo` objects are `{}`, and Bazarr reads their
`audioLanguages` to decide which subtitles are wanted. The `{MediaInfo …}`
naming tokens have nothing to render from.

## Upstream behavior (verified 2026-10-25)

Sonarr `develop` (Radarr shares the code), `MediaFiles/MediaInfo/`:

- `VideoFileInfoReader` runs a bundled ffprobe through FFMpegCore with
  `-probesize 50000000`, and again with `-probesize 150000000
  -analyzeduration 150000000` when the first audio stream has no channel
  layout. The primary video stream is the first that is not `mjpeg`/`png`
  cover art. It keeps container, video codec/tag/profile, bit rate, bit depth
  (from the pixel format), colour primaries and transfer, size, frame rate,
  scan type (field order `tt`/`bb`/`tb`/`bt` is interlaced), run time (video,
  else audio, else format duration), every audio stream (language, default
  `und`; codec; profile; bit rate, else the `BPS` tag; channels and layout;
  title) and every subtitle stream that states a language (codec, title,
  `forced` and `hearing_impaired` dispositions). For a PQ transfer it reads
  the first frame's side data. `GetHdrFormat` names Dolby Vision (by its
  configuration record's compatibility id), HDR10+, HDR10, PQ10 or HLG for
  bit depth ≥ 10 and BT.2020 primaries.
- `UpdateMediaInfoService` analyses at import and on a series scan for files
  with no info or an older `SchemaRevision`, when *Analyse video files*
  (`EnableMediaInfo`, default on) is set.
- `MediaInfoResource` exposes `audioBitrate`, `audioChannels`, `audioCodec`,
  `audioLanguages` (`/`-joined), `audioStreamCount`, `videoBitDepth`,
  `videoBitrate`, `videoCodec`, `videoFps`, `videoDynamicRange`,
  `videoDynamicRangeType`, `resolution` (`WxH`), `runTime` (`m:ss` or
  `h:mm:ss`), `scanType` and `subtitles`, formatted by `MediaInfoFormatter`.

## Decision

1. **Probe source.** ffprobe on the host: `SOLARR_FFPROBE` when set, else
   `ffprobe` on `PATH`. The Docker image installs Debian's `ffmpeg`. Without
   it nothing fails: analysis is skipped and a *File analysis* health check
   warns. ffprobe runs as a subprocess with a timeout and without a shell; the
   arguments follow upstream's, including the larger second probe and the
   first-frame read for PQ. The entire file has a 300-second budget across
   these probes (upstream sets none; a deeper probe over a remote mount can
   take minutes); shutdown cancels the active process. A killed process is
   reaped for at most five seconds, so one stuck in uninterruptible I/O on a
   hung mount never holds the reader. Disc and stream files (`.img`, `.iso`, `.vob`, `.m3u`,
   `.strm`) are skipped as upstream does. Bit depth comes from the pixel format's name
   (`yuv420p10le` → 10) or `bits_per_raw_sample`, as FFMpegCore's table would.
   A stream flagged `attached_pic` is cover art and never the video, even
   alone, so an audio file with a cover has no video track (amended
   2026-12-28). Among several other video streams `mjpeg`/`png` are still
   passed over as upstream does. Also kept, for the host only: the tags
   `title`, `artist`, `album`, `album_artist`, `composer`, `genre`, `date`,
   `disc`, `track`, `asin`, `isbn`, `publisher`, `comment`, `track_total`,
   `disc_total` and `language`, one line of at most 1024 characters each, from
   the container; an Ogg audio file keeps them on its stream, so there alone
   the first audio stream's are read too. No API answers them. For audio-only
   files (`video is None`), an audio stream whose language is unset or `und`
   inherits the container's `language` tag normalized to ISO 639-2/T when the
   parser knows it; explicit non-`und` stream languages and video files' audio
   tracks are left untouched (amended 2027-01-02).
2. **Storage.** A host table `media_info`, one row per managed file path, with
   the size and modification time it was analysed at, a schema revision, the
   facts as JSON and the last error. Keyed by path because several items can
   share one file. A row whose size, time or revision no longer matches is
   stale and analysed again; rows for paths no item records are pruned by the
   scheduled pass. Migration 0045 adds it.
3. **When.** The host setting `media_info.enabled` (default on, as upstream)
   gates everything. When an import completes or an item's file record
   changes (import, reviewed import, organize), its file is queued for one
   background worker, so the import never waits on ffprobe; the worker runs
   on a host that runs its scheduled tasks (`solarr serve`). A scheduled
   task, `media.analyse`, runs hourly and queues every managed file for that
   same worker, which decides whether it is due: the pass itself never
   `stat`s a file, so a slow or hung mount cannot hold the shared scheduler.
   A path already waiting is never queued twice, by the pass or by an
   import's two events, so a backlog does not grow each hour. Existing
   libraries, renamed files and replaced files catch up this way. The pass
   compares and prunes by an index of readings without their facts. A file that fails is retried no sooner than a day
   later unless it changes. The pass snapshots stored readings before managed
   paths so a concurrently imported file's fresh reading is not pruned.
4. **Native read.** `GET /api/v1/library/{owner}/{key}/media` answers the
   stored facts for a target's files, by item. The title page reads it beside
   the target detail and shows a short summary in each item's File cell.
   The target detail itself is unchanged, so its cost does not grow. Each row
   carries a `state`: `analysed`, `failed`, `skipped` (disc or stream file),
   `missing` (not on disk), `off` (analysis off or no ffprobe) or `pending`.
   Only `pending` can change without the file changing, and the page asks
   again only while some row is pending, at 2, 5, 15 then 30 seconds, for
   about fifteen minutes. That wait counts from the visit, and restarts when
   the set of pending files changes. While no reading can come (`off`),
   nothing is `stat`-ed and what is stored is answered unchecked. Stored
   facts that no longer decode count as no reading: the file is `pending`
   and read again. The read checks size
   and modification time, so a same-path replacement is `pending` until its
   new reading lands.
5. **Compat read.** `episodeFile.mediaInfo` and `movieFile.mediaInfo` carry
   upstream's `MediaInfoResource` fields, formatted as `MediaInfoFormatter`
   formats them (scene-name hints included), when a file has stored facts;
   otherwise they stay `{}` as today (ADR-0026 Decision 3).
   Series rows do not load facts they never return; episode facts load only
   when episode files are requested. A corrupt stored fact is ignored per
   file, preserving the rest of the list. The two
   upstreams differ in three places and each surface keeps its own: Radarr
   names no VVC codec, leaves an audio stream without a language out of
   `audioLanguages` where Sonarr writes `und`, and counts a run time's whole
   hours where Sonarr's wrap at a day.
6. **Setting surface.** `GET/PUT /api/v1/settings/media-analysis`
   (`enabled`, and the read-only `ffprobe` path found) and a *File analysis*
   panel on Media management, which also says which ffprobe was found.
7. **Health.** A live *File analysis* host check: disabled while the setting
   is off, a warning (`host-ffprobe`) while it is on and no ffprobe is found.

8. **A file that is no video is not imported** (added 2026-12-25; amends
   Decision 3). A completed-download import reads every video it will place,
   whatever its name states, before the transfer's lock and the host write.
   When ffprobe reports invalid data, the file is not placed: an existing file
   stays, a pack imports its other videos, and a transfer with nothing left to
   import fails and is blocklisted (ADR-0046, amended 2026-12-25).
   - Only that report counts. Analysis off, no ffprobe, a timeout, a spent
     budget, a disk or permission error, and a skipped disc or stream file say
     nothing of the file, which imports as before. ffprobe can also call a header it
     failed to read invalid, so the host first reads both ends of the file
     itself.
   - A file that changed in the last five minutes, or during the read, is held
     and read again at the next poll: one still being moved to its folder looks
     the same.
   - A reviewed import still places such a file, because a person chose it.

   Upstream (Sonarr `develop`, read 2026-12-25; Radarr shares the code) logs
   the ffprobe failure and keeps no media info; `NotSampleSpecification` then
   refuses the file with "Unable to determine if file is a sample", so it waits
   in the queue for a person. Upstream does the same for a missing ffprobe,
   which Solarr does not require. Solarr blocklists instead of waiting, so that
   another release is found.

## Alternatives

- **Bundling ffprobe in the wheel**, as upstream bundles it: a native binary
  per platform in a pure-Python wheel. The Docker image and the host's own
  package manager are simpler and keep the wheel pure.
- **A media server as the source.** It knows a file only after its own scan,
  and only for the files it serves.
- **pymediainfo / libmediainfo.** Another native library to install; upstream
  moved from MediaInfo to ffprobe in v4, and its formatter expects ffprobe's
  vocabulary.
- **Analysing inside the import.** Holds the host write while ffprobe reads a
  file over a possibly slow mount; upstream accepts that, Solarr's single
  write coordinator should not.

## Consequences

- A `stat` or ffprobe stuck on a hung mount holds the one worker (and a
  title's media read, while analysis is on) until the mount answers, as it
  holds every other file operation on that mount; shutdown still completes.

- The Docker image grows by Debian's `ffmpeg` package.
- A host without ffprobe works as before, with a health warning while
  analysis is on.
- `{MediaInfo …}` naming tokens render from these facts
  ([ADR-0050 Decision 10](0050-media-owned-configurable-naming.md)).
- A completed-download import waits on ffprobe, though never holding the
  transfer's lock or the host write: about a tenth of a second for a file on
  a local disk. After five minutes it starts no further file and imports the rest
  unread. An import held for another reason reads an unchanged file once. A
  reviewed import waits only when its name states media facts.
- Revision 2 adds the video stream's `stereo_mode` for `{MediaInfo 3D}`, so the
  hourly pass reads earlier files again. Their readings are served meanwhile, so
  an older 3D movie's name and facts omit 3D only until its re-read.
- Revision 3 preserves container-level `language` tags and fills unset/`und`
  audio-only stream languages from them, so existing audio readings stored with
  `language: "und"` re-analyse on the hourly pass while their prior readings
  continue to be served meanwhile.
