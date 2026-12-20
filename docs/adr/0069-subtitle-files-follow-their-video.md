# ADR-0069: Subtitle files follow their video

Status: accepted (2026-10-25).
Builds on: ADR-0021 (acquisition pipeline), ADR-0040 (completed-download
monitor), ADR-0045 (opt-in managed file deletion), ADR-0047 (reviewed import),
ADR-0050 (configurable naming), ADR-0052 (file organization).

## Problem

An import places only the video. A release that carries `Show.S01E01.en.srt`
or a `Subs/English.srt` loses it, and a subtitle placed beside a managed video
by hand or by Bazarr is left behind when Solarr renames, replaces or deletes
that video: it keeps the old name, which no player pairs with the new one.

## Upstream behavior (verified 2026-10-25)

Sonarr and Radarr `develop`, `Extras/`:

- `ConfigService`: `ImportExtraFiles` defaults to `false`,
  `ExtraFileExtensions` to `"srt"` (comma separated, dots and spaces trimmed).
- `ExtraService.ImportExtraFiles` runs after each imported video: it lists the
  video's folder (recursively when the folder name itself parsed as a
  release), keeps files with a wanted extension and hands subtitle extensions
  (`SubtitleFileExtensions`: `.aqt .ass .idx .jss .psb .rt .smi .srt .ssa .sub
  .txt .utf .utf8 .utf-8 .vtt`) to `SubtitleService`.
- `SubtitleService.ImportFiles` matches a file when its name starts with the
  video's name (case-insensitive), or when it parses to the same episodes
  (Sonarr) or the same title and year (Radarr). With no match it takes every
  candidate when the folder holds one video after samples are removed (and
  none when it holds more than two). Each match is named
  `<video name>[.copy][.iso639-1][.tags]<ext>`: the language comes from
  `LanguageParser.ParseSubtitleLanguage` (a trailing 2–3 letter ISO code,
  else a trailing language name), the tags (`forced foreign default cc psdh
  sdh`) from `ParseLanguageTags`, and a copy number is added only when two
  matches share language, tags and extension. A failure is logged and skipped;
  it never fails the import.
- `MoveFilesAfterRename` renames recorded extra files with their video.
  `ExtraFileService.Handle(EpisodeFileDeletedEvent)` recycles them when the
  video is deleted or upgraded (not when only its record is cleaned up).
  `ExistingSubtitleImporter` adopts subtitles found beside a video on a disk
  scan, which is how Bazarr's files become extra files.

## Decision

1. **Setting.** Host settings `extra_files.import` (default off) and
   `extra_files.extensions` (default `srt`), on
   `GET/PUT /api/v1/settings/extra-files` and in an *Importing* panel on
   Media management. Extensions are normalized as upstream and compared
   case-insensitively (upstream compares ordinally, so `.SRT` is skipped
   there); only subtitle extensions are imported, because subtitles are the
   only extra file kind Solarr manages. The compat `config/mediamanagement`
   resource is not served today and is not added here.
2. **Matching.** For each placed video, candidates are the completed
   transfer's files with a wanted extension (a reviewed import: the files in
   the video's folder, and below it when that folder is not the scanned
   folder itself). Upstream's three rules apply in order. "Same episodes" and
   "same title and year" become one media-blind rule: the owning module's
   claim for the subtitle's name names exactly the video's items. The
   only-video rule counts the transfer's videos in the video's folder, without
   samples.
3. **Naming.** As upstream, from the destination video's name. The parser
   gains `parse_basic_subtitle` (upstream's `ParseBasicSubtitle`) and
   `Language.iso639_1`, and its ISO table becomes upstream's full
   `IsoLanguages` (Sonarr's and Radarr's merged; the nine languages only that
   table names join `Language`). Extensions are written in lower case.
   Matches are grouped by the code they are written with, not by `Language`
   as upstream groups them, so Portuguese and Brazilian Portuguese (both
   `.pt`) are numbered rather than written over one another; repeated tags
   count once, as upstream unions them. A placement is a link or copy like
   the video's own, never a move, and never follows a symbolic link in the
   transfer. A completed download's placement replaces a file already at the
   destination name, which can only be this video's own earlier subtitle; a
   reviewed import's never replaces one, and treats an identical file there
   as already placed, so a retry places only what an earlier attempt did not.
   A reviewed import places subtitles inside the host write, after checking
   that the destination is still the video it published.
4. **Ownership is derived, not stored.** A managed video's subtitle files are
   the regular files in its folder named `<video name>.<anything><subtitle
   extension>`, where no other video in that folder has a longer name that
   also prefixes them. This needs no table or migration, covers files Bazarr
   or a person placed, and cannot drift from the disk. A subtitle named for no
   video is never touched.
5. **Following the video.** Organizing renames each subtitle with its video
   (`<new name><the part after the old name>`) once the video has moved,
   before its entry is marked done, so a retry or startup reconciliation
   finishes an interrupted rename; a subtitle that cannot be renamed is
   reported in the entry's message and does not fail it. Deleting a video
   (remove file, remove a title with its files) and replacing it on upgrade
   delete its subtitle files with the same containment and no-follow rules as
   the video. When an upgrade keeps the video's name, its old subtitles are
   still removed before the new release's are placed, as upstream recycles
   them. Removing only a record deletes nothing. A multi-item file's
   subtitles go when its last record does.

## Alternatives

- **An extra-files table, as upstream.** Needs a migration, an adopt-on-scan
  pass for Bazarr's files and recovery when the table and the disk disagree.
  Derivation answers the same questions from the disk itself.
- **Importing every extra file kind** (`.nfo`, images). Solarr writes no
  metadata files and upstream hands those to metadata consumers; out of scope.
- **Keeping old subtitles on a same-name upgrade.** Their timing belongs to
  the replaced release; upstream removes them and Bazarr fetches new ones.

## Consequences

- Off by default, as upstream: nothing changes until the setting is turned on,
  except that renames, deletions and upgrades now carry existing subtitle
  files along.
- A subtitle failure never fails an import, an organize entry or a deletion
  of the video: it is a note on the import or entry message, and a deletion
  logs it (its outcome is the video's).
- An import interrupted after it was recorded but before its subtitles were
  handled is not resumed for them: the next poll sees it imported. Its new
  subtitles are missing and, after a same-name upgrade, the old ones remain
  until Bazarr or a person replaces them.
- A same-name re-import after only the record was removed keeps subtitles
  left from the earlier file: without a record, nothing says the file there
  was replaced.
- The recycle bin upstream uses does not exist in Solarr; deleted subtitle
  files are unlinked, like the videos they belonged to.
