# ADR-0047: Reviewed import of existing files

Status: accepted (2026-09-25).

## Problem

Files that already exist on the host — an old collection, a download a client
finished outside Solarr, a failed acquisition's completed data — have no path
into the managed library. The only import today is `import_completed` for a
Solarr-grabbed transfer, which trusts the acquisition's claim and replaces the
destination (`_place`). A person bringing arbitrary files needs to see what
Solarr thinks each file is, correct it, see where it will be filed, and import
without any risk to the originals or to files already in the library.

## Current capability (verified 2026-09-25 at `a5783ba`)

- `ClaimCoordinator.resolve_path` reads a path against every media module and
  returns target-local claims; `select()` orders one target's claims best-first
  (ADR-0015, ADR-0023).
- `AcquirableModule.import_layout(items)` names a destination from canonical
  record data; `AcquisitionService._destination` joins it onto the target's
  recorded path (or `--library-root`), and `_refuse_foreign_destination`
  refuses a path another target has recorded.
- `ItemFileService.record` writes the present file and announces
  `ItemFileChanged`; root folders answer `covering(path)`.
- `DirectoryBrowser` lists directories only. No native or compatibility
  manual-import route exists.

## Upstream behavior

Sonarr's `ManualImportService` scans a folder recursively for video files,
returns every file with its series/episode reading and rejections (an unknown
series is a file with an empty episode list and an `UnknownSeries` rejection),
and imports a user-corrected list through the `ManualImport` command with an
import mode (move or copy/hardlink). An imported file that is not already in the
series folder **replaces** existing episode files as an upgrade. Radarr's
movie flow is the same shape.

## Decision

### 1. Native, three operations, media-blind host

`GET /api/v1/manual-import?folder=` scans; `POST /api/v1/manual-import/preview`
validates a reviewed selection without writing; `POST /api/v1/manual-import`
imports it and answers one result per file. The service
(`solarr/manual_import.py`) addresses opaque targets, uses the claim
coordinator, `select()`, `import_layout()` and the modules' presentations, and
never reads a media kind. Movies and episodes differ only through those module
operations (a movie layout covers exactly one item; an episode layout one
season).

No compatibility `manualimport` route is added. Mirroring upstream exactly
means its command queue, rejection vocabulary and replace-on-import semantics;
this slice deliberately refuses replacement (Decision 4), so a compatibility
route would misstate behavior. It stays a separate candidate.

### 2. Folder access

A scan names one folder explicitly. It must be an absolute, lexically normal
path (no `..`, no NUL), an existing readable directory, and not the filesystem
root. That is the same authenticated trust boundary as the existing directory
browser, which already lists any server directory. Scanning:

- walks at most 8 levels below the folder and reports at most 2 000 video files
  (`truncated` says when more exist). The cap counts each kind of file by itself
  (Decision 6); once one kind is at it, at most 2 000 more folders are read for
  the others, and what lies past them is treated as any folder not read;
- never follows a symbolic link, file or directory, so a link cannot pull
  content from outside the selected folder;
- lists only regular files with a suffix a registered module takes (the
  acquisition import's video set, and for audiobooks the audio containers);
- reads no file contents: where a file already sits at a proposed
  destination, the scan uses the records and the inode and says the file
  is adopted only if identical; the byte comparison happens at preview and
  import time.

Every import request restates the folder and a relative path. The host
re-validates the folder, rejects absolute or `..` relative paths, re-walks each
component without following links and requires a regular video file. A path
that fails any check is a per-file failure, never a partial copy.

The folder may be inside a root folder: a correctly named file already at its
destination is adopted in place (Decision 4) rather than duplicated.

### 3. Matching confidence

Matching is claim evidence, not a score. For each file the host resolves the
file name against every module and takes each claimed target's preferred
reading (ADR-0023). Only when the name alone claims nothing does it resolve the
path below and including the scanned folder, so folders contribute whatever
evidence the path parser reads from them. Name first matters for season packs:
an episode's explicit file-name reading must win over a pack folder's
full-season reading.

If neither unscoped reading claims the file, the host follows Sonarr's manual
import fallback: from the selected scan folder down toward the file, it uses
the first folder name that identifies a library target as scope, then reads the
remaining path against that target. This allows `Show/S01E02.mkv` to inherit
its series and `Show/Season 01/02.mkv` to inherit both series and season. The
selected scan folder's own name participates, so scanning the `Show` folder or
its parent has the same matching result. The fallback chooses the narrowest
valid file reading over an enclosing full-season reading. It never crosses the
selected scan boundary, and a folder title that identifies multiple targets is
never narrowed by whichever target happens to contain the parsed episode:
viable targets remain `ambiguous`; otherwise the file remains `unmatched` for
manual correction.

- `matched` — exactly one target claims the file. It is proposed with that
  claim's items and preselected for import when its preview is ready.
- `ambiguous` — two or more targets claim it. Every candidate is listed and no
  proposal is made; a person must choose.
- `unmatched` — no target claims it. A person may choose any library target and
  items.

A person may override any proposal with any owned target and any non-empty set
of that target's items. The host re-validates the choice through the same
layout rules; it does not re-require a claim, because correcting what the
parser could not read is the purpose of the review.

The file's quality is identified from the path reading when possible, falling
back to the `unknown` definition; it is recorded, not judged against the
profile. The retained release title is the file name.

### 4. No overwrite, no source change, idempotent retry

The destination is the acquisition import's: `import_layout` joined onto the
target's recorded path (or `--library-root`), with the source suffix. It must
lie under a stored root folder or the library root, and must not be another
target's recorded file. Per file, in order:

1. If every selected item already records this destination and the file is
   there, the result is `already_imported` and nothing changes.
2. If any selected item records a **different** existing file, the file is
   refused. Upstream would replace it; replacement and cleanup of the previous
   file belong to upgrades and file organization (ADR-0052), not to a review import.
3. If the destination does not exist, bytes are staged beside it by hard link
   (or copy when linking is impossible) and published with a no-clobber link
   (`os.link` fails if anything appeared), falling back to an existence check
   plus rename only where the filesystem cannot link. The staged name is
   removed on any failure.
4. If the destination exists and is the source itself or holds byte-identical
   content, it is adopted: this is both in-place adoption and recovery from an
   interruption between placing bytes and recording them. Anything else at the
   destination is a collision and is refused.
5. Each item's record is re-checked and written under the host write
   coordinator. The records are separate store writes; a crash between
   them leaves a partial set that the next request completes (step 4).

Sources are never moved, renamed, truncated or deleted; there is no move mode in
this slice. Because every step is decided from the filesystem and the item file
records, recovery needs no separate journal: after a restart, the same request
(or a rescan, whose previews say `already_imported`) completes what is missing
and never duplicates a record or a file. Results are returned per file and are
not stored as history; the durable effect is the item file records themselves.

Imports are serialized in-process so two concurrent requests cannot interleave
on one destination; the request runs synchronously because hard links are
immediate and a cross-filesystem copy of one selection is bounded by the
selection.

### 5. The review is grouped, and can add a title

A flat list of files could not be reviewed: a 60-file folder was 20 screens.
The client groups what the scan answered: files that need a person first, then
those ready, then those already imported; within each, one group per title and
section, and one for all titles that are a single item. To let it, a candidate
carries the `group` all its items sit in, and an unmatched file a `reading`: the
title and year its name or folder states, matched or not. Both come from the
media modules and the parser, so the client reads no file name itself. A folder
name counts as a title only with a year or a folder below it; `movies/clip.mkv`
states none.

Every destination stays visible before an import: the group shows the folder its
files share, and each file its full path one fold away.

An unmatched group offers *Add this title*: the Add page's own search and form in
a dialog, with the title filled in and without *Search now*, because what is
missing is about to be imported. The folder is then read again. Corrections,
choices and results are kept by path beside the scan, so that read loses nothing
a person settled. Only an explicit scan starts over.

### 6. Items of several files

A module's content classifier says which files it takes and which of them are
one item (ADR-0091). The scan walks for every suffix a registered module takes
and lists each unit as one entry: `path` is its first file and `parts` lists all
of them in order. A film or an episode is a unit of one file and is imported as
above.

A module may say its files are only companions beside another kind's. An
audiobook yields to video. Audio is grouped as though no video were there, so a
book always has all its discs; an entry is a companion when any of its files has
a video in its own folder or in one between it and the scanned folder, the
scanned folder excluded. A companion is never proposed: one that matches a title
is listed with that match and says it lies beside a video, so a person can still
choose it, and one that matches nothing is left out. Audio directly in a scanned
folder that also holds a video is listed but not proposed. `theme.*`, and
anything in a `theme-music`, `soundtrack`, `soundtracks` or `ost` folder, is not
listed and cannot be imported where the folder holding the file, or holding that
folder, also holds a video; elsewhere, and for a video above the scanned folder,
these are ordinary names. The 2 000 file
cap counts each kind by itself and companions apart: a companion past it does
not truncate the scan, but blocks the entry it may belong to.

An audiobook is a folder's audio files, `CD`, `Disc`, `Disk` and `Part` folders
folded into it; each `.m4b` is its own book, and each `Volume` folder is one of
several volumes, never proposed. Otherwise only the names say which files of a
folder belong together:

- files whose names differ only in numbering are one book;
- numbered chapters are one book whatever each is called, where all say the
  same before the number (`01 - Prologue`, `02 - The Desert`; names alone
  cannot tell these from `01 - Book One`, `02 - Book Two`, so the review lists
  every file);
- chapters lying beside other files are one entry that is not proposed;
- files lying both beside and in disc folders are one entry, not proposed unless
  the loose ones are chapters of one book; a lone one must be numbered;
- any other files stay apart and are not proposed;
- `.m4b` files of one numbered name are listed apart and not proposed.

A request's `path` stands for the unit the scan answered it for. Naming any
other file of several is refused. `paths` states a person's own choice: a
group, in their order unless the tags order every file, or one file of a unit
the scan was unsure of. One request list may name a file once, however it
spells it.

A unit in a folder the walk could not read whole (a cap, a depth limit, an
unreadable folder, an unreadable name, a symbolic link) is blocked, since files
may be missing from it.

Preview and import probe a unit's files within one time budget, order them by
disc and track when every file's can be told and no two agree (by name
otherwise), grade them, and refuse a file with no audio or one tagged with
another recording's ASIN. Without ffprobe, or past the budget, files are
ordered by name and graded by container.

Several files are published through the journal (ADR-0091 section 4), under
the same rule of no overwrite: a destination holding the source's very bytes is
adopted as it is, any other file there refuses the import, and an item that
still has any file is refused. A repeat of the request first takes up the
unfinished import.

Files that all lie in the title's own folder already, under other names than
the layout gives, are recorded where they are in one write: nothing is linked,
copied or renamed, which would leave a player every chapter twice. A book of
one file is no exception, since a player reads the copy as a second part;
organizing can rename it later. Where another file already has the name the
layout gives, that one may be the book: a lone file not yet recorded is then
treated by Decision 4, adopted under that name if identical and refused if not.
Where only some of several files lie there under other names, the import is
refused until they are all in one place; a file already at its destination is
adopted. A film or an episode is still placed at its destination (Decision 4).

## Consequences

- A person can adopt an existing collection in place or file copies of
  outside data without risking either side.
- Replacing an existing file through a review import is not possible; the
  result explains the refusal and the existing removal or upgrade paths apply.
- Naming is the current media-owned layout; ADR-0050 changes it for future
  imports without changing this contract.
- A large cross-filesystem copy blocks its request; a job-backed import is a
  later option if dogfooding shows it matters.
