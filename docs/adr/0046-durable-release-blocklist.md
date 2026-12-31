# ADR-0046: a durable, target-scoped release blocklist excludes a release from automatic choice

- Status: accepted
- Date: 2026-09-25
- Scope: `solarr.blocklist`, `AcquisitionService` decision path, blocklist
  storage (migration 0022), native `/api/v1/blocklist`, compatibility
  `/{sonarr,radarr}/api/v3/blocklist` and queue removal, web Downloads, History
  and Blocklist views
- Builds on: ADR-0022 (decision gates), ADR-0035 (manual override and queue
  removal), ADR-0040 (monitor retains invalid data), ADR-0044 (durable search
  operations), ADR-0045 (opt-in deletion)

## Context

ADR-0035 recorded that clearing a queue entry does not stop the next search
choosing the same release again. A person who removes a fake, passworded or
wrong release therefore has no way to recover except repeatedly removing it.
Sonarr and Radarr solve this with a blocklist consulted by every decision.

The pinned upstream contracts (Sonarr 4.0.19.2979, Radarr 6.3.0.10514; the
pinned OpenAPI copies in `tests/fixtures/compat_scope/openapi/` and the tagged
`BlocklistController`, `BlocklistService` and `QueueController` sources) were
checked before this decision:

- A blocklist entry is scoped to one series or movie and records the source
  title, protocol, indexer, quality, languages, custom formats, date and
  message; Sonarr additionally records the episode ids.
- `GET /api/v3/blocklist` pages with `page` (1), `pageSize` (10), `sortKey`
  and `sortDirection`, defaults to `date` descending, and filters by
  `seriesIds`/`movieIds` and `protocols`. Radarr also serves
  `GET /api/v3/blocklist/movie?movieId=`. `DELETE /api/v3/blocklist/{id}`
  answers an empty 200; `DELETE /api/v3/blocklist/bulk` takes `{"ids": [...]}`
  and answers `{}`. Neither surface can create an entry directly.
- Entries are created by queue removal:
  `DELETE /api/v3/queue/{id}` and `DELETE /api/v3/queue/bulk` take
  `removeFromClient` (true), `blocklist` (false), `skipRedownload` (false) and
  `changeCategory` (false). `removeFromClient` removes the item from the client
  **with its data**; `blocklist` marks it failed ("Manually marked as failed"),
  which blocklists it and, unless `skipRedownload`, searches again. The tracked
  entry leaves the queue in every case. An unknown single id is 404; unknown
  bulk ids are skipped.
- Matching is per series/movie: a torrent with an info hash matches an entry
  with the same hash; otherwise the title must match and, for torrents, the
  indexer; usenet compares publish date or size across indexers.
- A blocklisted release is a rejection the automatic search obeys and the
  interactive search shows, and an interactive grab can still override it.

Solarr's `Release` carries no GUID, info hash or publish date, and the plugin
contract is frozen. The durable identity therefore has to be derived from what
the host already holds.

## Decision

1. **Scope is the library target.** An entry belongs to one opaque
   `owner/key` target, like upstream's series or movie. It records the items
   the blocked acquisition covered for display and compatibility
   (`episodeIds`), but matching ignores items: a blocked season pack is
   refused for any later search of that series, including a single-episode
   search, and a blocked single-episode release is refused whichever items
   ask. Removing the target removes its entries, as upstream does on
   series/movie deletion.
2. **Release identity is derived, conservatively.** An entry stores the
   release title, protocol, indexer key, size and, when the release's download
   URL is a magnet link, its BitTorrent info hash (hex; base32 is converted).
   The download URL and info URL themselves are never stored, because indexer
   URLs carry API keys. A candidate matches an entry of its target when the
   protocols agree and:
   - both carry an info hash and the hashes are equal (a hash match wins across
     indexers and titles; different hashes never match); otherwise
   - the titles are equal ignoring case and surrounding whitespace, and either
     the indexers are equal, or both sizes are known and equal, or the entry
     recorded neither indexer nor size.

   The second rule blocks the same release returned by a second indexer when
   its size proves it is the same file, and does not block a same-named
   release of a different size from a different indexer. An entry with no
   indexer and no size (missing identity) blocks every release of that exact
   title and protocol for the target: over-blocking one title is recoverable by
   unblocking, while a regrab loop is not.
3. **Blocking is idempotent.** Blocking an acquisition whose release already
   matches an entry of the same target returns that entry instead of creating
   a duplicate; the response states whether the entry is new. An acquisition
   with no release (a search that grabbed nothing) cannot be blocked.
4. **The rejection is one gate in the shared judgement.** `_judge` consults
   the target's entries once per assessment, after the claim check (a release
   that is not this target's is still not grabbable) and before the profile.
   A matching release is refused with `release is blocklisted since <date>:
   <reason>` and carries the entry id. Every automatic path — search
   operations, retry, upgrades and compatibility commands — goes through that
   judgement, so all of them exclude it, across restart, because the entries
   are durable rows read per assessment.
5. **Manual results explain; a manual grab may override.** The manual search
   lists a blocked release as refused with the reason and `blocklist_id`, and
   keeps it `grabbable`, matching ADR-0035 and upstream's interactive-grab
   override. A grab over the blocklist records `grabbed over the blocklist: …`
   and does not remove the entry: the entry still protects automatic search,
   and unblocking is an explicit act.
6. **Removal, deletion and search stay separate choices.** The native
   `POST /api/v1/blocklist` blocks the selected acquisitions and, per request,
   optionally removes each queue entry (cancelling its transfer), optionally
   deletes downloaded data (only with removal; default false), and optionally
   starts a durable search operation for exactly that acquisition's target and
   items. Order per acquisition is block, then removal, then search; a failed
   block skips the rest, a failed removal skips the search, a search for an
   entry still downloading and not removed is refused (it would start a second
   transfer beside the blocked one), and every outcome
   (entry, whether it was new, removal/detach/deleted-data, search operation or
   refusal) is reported per acquisition. Search reuses ADR-0044: an exact
   repeat joins, an overlap is reported busy. Block-only never touches the
   client or the disk.
7. **History is not rewritten.** Blocking does not append an acquisition
   transition or change an acquisition's state; the blocklist entry is its own
   dated, append-until-removed record with the acquisition id it came from
   (no foreign key, so it outlives queue removal). History rows can offer the
   block action while their acquisition record exists. History keeps only the
   acquisition id, not a release identity, so a row whose record was removed
   says it can no longer be blocked instead of offering the action, and a
   block that fails as unknown refreshes the history that offered it.
   *Amended 2026-10-20:* the host names neither release nor title once
   the record is gone, so the row's "The acquisition was forgotten" is that
   statement; the separate "can no longer be blocked" line is gone, and Block
   sits in the row's overflow.
   *Amended 2026-12-02:* removing an entry keeps what it was about
   (target, items, release title, quality, score) in `removed_acquisitions`,
   written in the removal's transaction. History rows still name their title
   and release, as Sonarr's and Radarr's do, and say "Removed from Downloads"
   instead of offering a link or Block; blocking still needs the live record.
   Nothing is backfilled for entries removed before migration 0052. One row per
   removed entry was chosen over columns on every history row, which would
   repeat the same facts, and over keeping the entry with a removed mark, which
   every queue and transfer query would have to exclude.
8. **Unblocking restores eligibility immediately.** `DELETE
   /api/v1/blocklist/{id}` and `POST /api/v1/blocklist/unblock` delete entries;
   the next assessment reads the remaining rows. Unknown bulk ids are reported
   as missing rather than failing the request.
9. **Compatibility mirrors upstream.** Blocklist ids are the entry's integer
   id. A surface lists only entries whose target it projects. The list pages
   with upstream's defaults and sort keys, `DELETE` routes answer upstream's
   bodies, and entries carry `sourceTitle`, `protocol`, `indexer`, `message`,
   `date`, projected `quality`, `languages`, `customFormats` and the projected
   series/movie with `seriesId`/`episodeIds` or `movieId`. Compatibility queue
   removal honours `removeFromClient` exactly as upstream — including removing
   the download's data — because that is the documented upstream contract a
   compatibility client asked for; `changeCategory` has no Solarr equivalent
   (`downloadClientHasPostImportCategory` is already false) and only leaves the
   transfer untouched. `blocklist=true` creates an entry with
   `Manually marked as failed` and, unless `skipRedownload`, submits a search
   for the entry's items. An entry blocked but not removable answers upstream's
   validation-failure shape rather than 404, which means an unknown id. The
   native API remains opt-in for deletion.

## Consequences

- A person can recover from a bad release by blocking it, with or without
  cancelling the transfer, and by asking for a replacement search explicitly.
- Automatic failed-download replacement (upstream's "redownload failed") is
  still not automatic: ADR-0040's monitor marks an invalid transfer failed and
  retains it, and nothing blocks or searches without a person. Loop prevention
  for that policy is left to a later decision.

  > Amended 2026-10-11: one failure is blocked without a person. A
  > completed transfer whose client-reported files are **all** of known
  > non-video classes, optionally beside a sample, fails the acquisition
  > **and** records an entry for its release. The classes are: executables,
  > scripts and links (`.exe`, `.bat`, `.cmd`, `.com`, `.scr`, `.msi`, `.lnk`,
  > `.ps1`, `.vbs`, `.js`, `.jar`, `.apk`, `.dll`, `.sh`, `.url`, …);
  > archives and their volumes (`.rar`, `.r00`…, `.001`…, `.zip`, `.7z`,
  > `.tar`, `.gz`, …), since Solarr never extracts; and the text, subtitle,
  > image and verification files beside a release (`.nfo`, `.txt`, `.srt`,
  > `.sub`, `.idx`, `.jpg`, `.png`, `.sfv`, `.par2`, `.nzb`, `.torrent`, …).
  > A sample is a video whose file or folder name says `sample` and which is
  > smaller than the largest file not so named; it is never imported. The
  > entry's reason is `Import failed: completed transfer contains no video
  > file` (or `… contains only a sample and no video file`), and the
  > acquisition message ends `; release blocklisted`. The block and the
  > failed state are one host write, re-checked under it: a record a removal
  > or another import settled meanwhile is neither failed nor blocked.
  >
  > Not blocked (superseded 2026-12-25, below): a transfer with any file of an unknown type and no video
  > (`completed transfer contains no recognised video file`), and one that
  > names a video the host cannot see (a path or mount problem, which is
  > retried rather than failed, ADR-0021). Video is
  > upstream's `MediaFileExtensions` set less playlists, streams, DVD
  > metadata and generic binaries, shared by the completed-download and the
  > reviewed import.
  >
  > Why: a failed acquisition freed its items and the next RSS sync or sweep
  > grabbed the same fake release again, hourly, so a real release could
  > never win. Upstream differs, and this is deliberate: Sonarr/Radarr fail
  > (and so blocklist through `FailedDownloadService`) only downloads rejected
  > for an opt-in dangerous or executable extension (`RejectedImportService`:
  > `ImportRejectionReason.DangerousFile`/`ExecutableFile` with the indexer's
  > `FailDownloads` setting), while "No files found are eligible for import"
  > only warns and leaves the download import-pending in the queue, tracked
  > and therefore not regrabbed. Solarr's import fails the acquisition
  > instead, so blocking is what prevents the loop. The entry uses the
  > identity and idempotent store of Decisions 2–3 (info hash when the
  > download URL is a magnet, otherwise title with indexer or size), so the
  > same torrent from a second indexer is refused too. The transfer and its
  > data stay in the client, as ADR-0040 Decision 4 retains every failed
  > import; no replacement search is started, the items are simply wanted
  > again. Unblocking stays a person's explicit act.

  > Amended 2026-10-11: a sample no longer needs a larger file beside
  > it. Two name rules apply to a video the host can see, with different
  > weight:
  >
  > - **Sample folder (blocks).** A video is a sample **whatever its size**
  >   when a folder between the transfer's root and the file is named exactly
  >   `sample` or `samples` (case-insensitive, any depth). Like the size rule
  >   above, this is evidence enough to block: `Sample/x-sample.mkv` beside
  >   only an `.nfo` or `.srt` fails and is blocked as "only a sample" instead
  >   of being imported as the item. A folder that only contains the word
  >   (`Sample (2019)`) is not a sample folder.
  > - **Sample stem (never blocks; superseded 2026-12-25, below).** A video whose stem ends `-sample`,
  >   `.sample` or `_sample` and that is under 200 MiB is not imported. If
  >   that leaves no video, the acquisition fails with `completed transfer
  >   contains only a video named as a sample` and **no** entry. The same
  >   ending is also a title's (`Show.S01E01.The.Sample`) or a release group's
  >   (`x264-SAMPLE`), so the stem is not proof: at a real size such a file
  >   imports, and a small one is left for a person rather than blocked for
  >   good. A stem-named video that is also smaller than a larger non-sample
  >   file is still a sample by the size rule and still blocks.
  >
  > The transfer's root is the deepest folder holding every reported file:
  > `DownloadStatus` carries only absolute paths, so folders above it are
  > taken to be the client's (`downloads/samples/Release/…` imports). The gap:
  > when every reported file sits inside one `Sample/` folder (a single-file
  > transfer of `Sample/clip.mkv`, say), that folder is the root and does not
  > count, so a large enough video there imports. Closing it needs the
  > transfer's own folder (qBittorrent's root, SABnzbd's `storage`) in the
  > plugin contract, which this amendment does not change.
  >
  > Archive volumes: a bare three-digit suffix (`.001`–`.999`) is a volume
  > only when a `.rar`, `.zip` or `.001` of the **same stem in the same
  > folder** is in the transfer; a lone `.001` is the first split part itself
  > and counts. Otherwise (a raw `Movie.264`, even beside an unrelated
  > `Subs.zip`) it is an unknown type and fails without a block. `.rNN` and
  > `.zNN` volumes are unchanged.
  >
  > Why: the folder rule is upstream's: `DiskScanService.FilterPaths`
  > (Radarr `sample[s]?`, Sonarr `samples`, develop branch) drops any path
  > whose base-relative folders include it, before size or runtime are looked
  > at. Upstream's `DetectSample` is runtime-based (ffprobe runtime against
  > the expected runtime, `.flv` always a sample; Radarr also never calls
  > `.iso`/`.img`/`.m2ts` one) and has no name or size rule. Solarr reads no
  > runtime, so the scene `-sample` stem stands in for it, bounded by a size
  > cap and kept off the permanent blocklist because a name can be a title.
  > The 200 MiB cap is Solarr's own: above most scene samples and below most
  > real episodes and films; a short SD episode or webisode whose name ends
  > that way can fall under it, which is why that failure is never a block.
  > Conversely a scene sample over 200 MiB outside a `Sample/` folder and
  > with no larger sibling is imported as the item.

  > Amended 2026-12-25: every transfer with nothing to import is blocked. This
  > ends the two exceptions above (an unknown file type and no video, and only a
  > small video whose stem says `sample`) and adds a transfer none of whose
  > videos is a file of the grabbed items (`completed transfer has no file this
  > release's items could import from`). It covers a person's grab as well: the
  > item still has no file, so the next RSS sync would repeat the grab.
  >
  > While any video the client lists is not there for the host, the import is
  > held and retried instead: the client may still be moving the files.
  > Failures of the destination, such as one another title's file holds, are the
  > library's to fix and still block nothing.
  >
  > Why: these failures freed their items, so the next RSS sync or sweep grabbed
  > the same release, which failed again. The names prove nothing against the
  > release, but the same transfer fails the same way each time. Upstream has no
  > loop because it keeps such a download import-pending in its queue, tracked
  > and never regrabbed. A temporary hold was rejected: it only slows the loop.
  > The data stays for a reviewed import, and a person can still grab the release
  > (Decision 5).

- A release indexed with a different title and no magnet hash, and of a
  different size, is not recognised as the blocked one; that is the price of a
  frozen release contract without GUIDs, and the manual search shows it
  accepted so a person can block it too.
- Migration 0022 only adds `release_blocklist`; existing data is untouched.

## Alternatives rejected

- Adding a GUID/info-hash field to the plugin `Release`: correct long-term, but
  a frozen-contract change across every adapter; the derived identity is
  compatible with adding it later as a stronger first rule.
- Treating the download-client handle as an info hash: rejected by ADR-0044
  because handles are opaque.
- Storing the download URL for matching: it leaks indexer credentials into a
  table the compatibility surface projects.
- Item-scoped matching: a pack and its episodes would dodge each other's
  entries, and upstream scopes by series/movie.
- Blocking inside the profile policy: the blocklist is host state, not a
  profile judgement, and `decision.py` stays a pure function of its inputs.

## Amendment: bounded replacement after an import failure

[#166](https://github.com/solarr-app/solarr/issues/166) enables a follow-up
search after an automatic grab fails completed-download import and its failure
and blocklist entry commit together. The original transfer and data stay in
the client. Interactive grabs keep their existing blocklist behavior and never
initiate this search.

Search only the failed acquisition's still-unmet monitored items that the
wanted policy allows improving, including incomplete items due a repair.
Respect minimum availability, enabled media types and live acquisitions.
Submit through the existing durable search coordinator, which joins identical
searches, refuses overlapping scopes and uses the shared blocklist judgement.
When the replacement creates an operation, the operation checks monitoring
again before searching and before dispatch. If any requested item is no
longer monitored, the reserved scope stops as a whole. A busy scope or the host stopping before
submission leaves recovery to the regular search paths.

Allow at most two follow-up searches per target in a rolling 24-hour window.
Count distinct recent import-failure blocklist entries, including the current
entry and any interactive import failures. Counting failures is conservative
when a search was ineligible or joined another search. This uses durable
evidence that survives restart and acquisition removal, and a target-wide
budget limits searches for overlapping packs and episodes. Unblocking removes
that entry from the count. The diagnostic log names the limit when it prevents
a search. Periodic searches and explicit searches remain available. A separate
attempt ledger could count only searches that ran and survive unblocking, at
the cost of another durable lifecycle.
