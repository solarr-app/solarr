# ADR-0064: Stalled download handling

Status: accepted (2026-10-16).
Builds on: ADR-0018 (plugin contract), ADR-0040 (completed-download monitor),
ADR-0046 (release blocklist), ADR-0029 (compat queue status vocabulary).

## Problem

A torrent with no connections, or a magnet whose metadata never resolves,
stays in the queue as "downloading" forever. Its items stay claimed, so no
RSS pass or sweep replaces the release, and nothing tells the user. The
qBittorrent adapter maps `stalledDL` and `metaDL` to plain `DOWNLOADING`
and keeps the raw state only in its message.

## Upstream behavior (verified 2026-10-16)

Sonarr `develop` (Radarr shares the code):

- `Download/Clients/QBittorrent/QBittorrent.cs`: `stalledDL` gives
  `DownloadItemStatus.Warning` with "The download is stalled with no
  connections". `metaDL` and `forcedMetaDL` give `Queued` with "qBittorrent
  is downloading metadata" (a `Warning` only when DHT is off).
- `Queue/QueueService.cs` copies the item status into the queue `status`
  and its message into `errorMessage`. `trackedDownloadStatus` stays `ok`,
  `trackedDownloadState` stays `downloading` and `statusMessages` is empty:
  `TrackedDownload.Warn` is used only for import problems.
- `Download/FailedDownloadService.cs` acts only on `Failed` or encrypted
  items. A `Warning` never triggers failed handling, and no client or
  monitor applies an age limit. Stalled handling is display-only.
- Third-party cleaners fill the gap. Decluttarr's `remove_stalled` and
  Cleanuparr's stalled rules count consecutive stalled checks (minimum 3,
  reset on progress), then remove the download, blocklist the release and
  search again. Both are off by default.

## Decision

1. **Contract signal.** `solarr_plugin_api.DownloadStatus` gains an optional
   `stalled: bool = False`: the client reports the transfer cannot progress
   for lack of sources (no connections, or magnet metadata unresolved). A
   defaulted field on the frozen dataclass is source-compatible, so the
   contract version stays 1. `DownloadState` gains no member; a stalled
   transfer keeps its state.
2. **qBittorrent.** `stalledDL` is `DOWNLOADING`, `stalled=True`, message
   "The download is stalled with no connections". `metaDL`/`forcedMetaDL`
   are `QUEUED`, `stalled=True`, message "qBittorrent is downloading
   metadata". The DHT-off warning is not ported: the adapter does not read
   client preferences, and the stall clock covers an unresolvable magnet.
3. **Display.** The compat queue shows a `DOWNLOADING` stalled row as
   upstream does: `status: "warning"`, `errorMessage` the client message,
   `trackedDownloadStatus: "ok"`, `trackedDownloadState: "downloading"`,
   no status messages. A stalled `QUEUED` row stays `queued` and carries the
   client message as `errorMessage`, as upstream's queue copies every item's
   message; an ordinary queued row's client wording stays out. The native
   live download status carries `stalled`, and the UI shows a *Stalled* pill
   in the attention tone. Reads stay read-only.
4. **Stall clock.** The download monitor keeps, per grabbed acquisition, the
   time of its last progress (monotonic, in memory). A poll of a `QUEUED` or
   `DOWNLOADING` transfer that moved no bytes since the previous poll leaves
   the clock running when the transfer is flagged `stalled`, or is
   `DOWNLOADING` and its `remaining_bytes` did not fall (or, without byte
   counts, its `progress` did not rise). Bytes beat the flag: qBittorrent's
   `stalledDL` is a zero download rate at that instant, which a bursty
   torrent can show at every poll while it still progresses. Any other
   observation restarts the clock: progress, `QUEUED` without the flag, a
   status error, a flag on any other state, nothing measurable at all, and a
   transition (state change, the flag clearing, another client or handle),
   so resolved metadata starting to download gets the whole timeout.
   Usenet and third-party clients that report no stall flag are covered by
   the byte rule. A restart forgets the clock, so a stall is measured from
   the first poll after start-up; no migration is needed.
5. **Auto-fail, opt-in.** Host settings `stalled_downloads.enabled` (default
   off) and `stalled_downloads.timeout_minutes` (default 60, range 15–1440),
   exposed at `GET/PUT /api/v1/settings/stalled-downloads` and in the
   *Stalled downloads* panel of the *Download clients* settings section.
   While the setting is off every clock is forgotten each pass, so turning it
   on measures from the next poll instead of failing stalls that were only
   displayed; lowering the timeout applies to running clocks at once. When
   enabled, a clock older than the timeout makes the monitor call
   `BlocklistService.block_acquisitions(reason="Stalled: no progress for N
   minutes", remove=True, delete_data=True, search=True)`, the path behind
   manual *Mark as failed* and compat `DELETE queue/{id}?blocklist=true`.
   The release is blocklisted, the transfer and its partial data removed,
   and a search queued for the same items. The call runs under the
   transfer's lifecycle lock after re-reading the entry, and is skipped when
   the entry is no longer that grabbed transfer (imported, removed or
   regrabbed since the poll). Manual grabs are treated the same: the feature
   is opt-in and the user chose the timeout.
6. **Outage guard.** When two or more watched transfers on one download
   client showed no movement at their last poll and none of its transfers
   moved, auto-fail is held for that client, with one warning per episode:
   a client that lost its connection stalls everything at once. Clocks keep
   running, so the stalls fail once any transfer on that client moves again.
   A lone stalled transfer, or one stalled beside progressing ones, still
   fails. Transfers neither moving nor stalled (an ordinary queued one) do
   not count either way.

## Alternatives considered

- **Warning only (upstream parity).** Leaves the claimed items unreplaced;
  the user asked for automatic recovery. Kept as the default.
- **New `DownloadState.STALLED` member.** Changes the vocabulary every host
  `match` and the frontend map depend on; a stall is a quality of a
  downloading or queued transfer, not a lifecycle state.
- **Durable stall timestamps.** A column (or a per-poll message change,
  which appends history every poll) survives restarts but costs a migration
  and write churn for a timer measured in tens of minutes.
- **Strike counts (Decluttarr/Cleanuparr).** Equivalent to elapsed time at a
  fixed 60 s poll interval; minutes are what the user can reason about.
- **Retain the failed record (ADR-0040's `_fail_and_block`).** Keeps a
  `FAILED` row but leaves the transfer in the client and needs a separate
  search; the manual mark-failed path already does all three in order.

## Consequences

- A stalled download is visible without opening the client, through both
  APIs and the UI.
- With the setting on, a dead torrent is replaced after the timeout; a
  slow-but-moving one is not, since any byte progress restarts the clock,
  even under qBittorrent's momentary `stalledDL`.
- A Solarr restart, or turning the setting on, delays auto-fail by up to one
  timeout. Lowering the timeout can fail a long stall at the next pass.
- A client-wide outage holds auto-fail rather than replacing every download
  on that client; the cost is that two genuinely dead torrents alone on one
  client wait until something there moves, and are shown as stalled meanwhile.
- Third-party adapters gain stall display by setting `stalled`, and get the
  byte-progress rule without changes. SABnzbd reports every running job as
  `Downloading`, so its adapter reports a job waiting behind the active one,
  or held by a global pause, as `QUEUED`, which never runs the clock.
