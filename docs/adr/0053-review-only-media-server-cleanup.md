# ADR-0053: Review-only cleanup from media-server activity

- Status: Accepted
- Date: 2026-09-26
- Builds on: [plugin host](0018-server-plugin-host-before-prowlarr-sync.md),
  [operation guarantees](0051-domain-owned-operation-guarantees.md)

## Decision

Add a `media-server` plugin kind, initially a bundled Jellyfin connector loaded
through `solarr.media_servers`. Reuse the generic configured-instance lifecycle,
manifest-driven settings editor and secret handling. Activity is a separate
contract, not optional methods on metadata discovery. Plugins own HTTP; the host
owns cleanup policy, scans, exclusions and storage. No new dependency is needed.

This is review only: no deletion, unmonitoring, torrent removal or request writes.
The connector exposes only probe and read-only snapshot methods. Current Jellyfin
play state is a lossy aggregate, so the product says **no recorded viewing**,
not “never watched.” Explicit played state, positive play count, last-played date
or nonzero playback position all count as viewing. Missing or malformed data is
unknown. Clearing Jellyfin history cannot be distinguished from no retained play.

## Activity and matching contract

A snapshot enumerates all server accounts, including disabled/hidden users, and
a complete paged global inventory plus a complete per-user inventory. Missing
visibility for any account makes that item's viewing state unknown. Any failed
page, inconsistent totals, duplicate identities or empty user scope refuses a
successful complete snapshot. HTTP calls, response sizes, page counts and total
scan elapsed time are bounded; the elapsed budget grows with the pages a scan
must fetch (overall plus per account) up to a three-minute ceiling, because a
fixed figure fails households with many accounts. Scans share the single
generic job worker, so a scan near its ceiling delays jobs queued behind it. No redirects may carry credentials
elsewhere. The global inventory reads movies, series, seasons and episodes;
per-user sweeps read only movies, series and episodes, the members whose viewing
is used, since Jellyfin's per-account season rollups dominate sweep time.
Season/series `keep` tags protect their descendants through explicit hierarchy,
not assumed Jellyfin inheritance. Jellyfin lists each file as an episode, so two
files of one episode at the same locator are merged into one member: viewing of
any copy counts and a keep tag on any copy protects, while no recorded viewing
and a known date added (the newest) require every copy.
Amended 2026-10-10. A case-insensitive `keep` on any member protects the whole
reviewed title. The returned activity values retain opaque server IDs, kind,
provider IDs, added dates, nullable viewing and member locators.

Media modules supply cleanup descriptors: opaque local target/item identities,
provider IDs, external kind, preset and item locators. Movie editions use the
empty locator; TV uses season/episode pairs and identifies anime from its own
absolute-number preference. The host never branches on TV/movie identity.
Match only a unique same-kind target with an exact normalized provider-ID
intersection and no conflicting shared namespace. Multiple possible matches,
conflicting IDs, absent IDs and missing/duplicate managed-item locators are
reported for review, never guessed from titles or paths. Every locally managed
item must be covered; whole-series viewing includes all external episodes,
including those not currently stored in Solarr. Multi-episode ranges may map
several locators to one external file. Distinct ambiguous editions stay unknown.

Amended 2026-12-29. A connector's manifest names the media kinds its history
covers, and a scan judges only titles of those kinds; one naming none covers
movies and series. A second bundled connector, Audiobookshelf, covers
audiobooks, which adds the `audiobooks` preset. A book matches on the ASIN of its
recording.

Amended 2026-12-31. Cleanup stays review only, and a snapshot only reads. Separately, a
connection may ask its server to read changed title folders again: an optional
`library-update` capability (`LibraryUpdatingMediaServer`), off by default through the
connection's own `update_library` setting. It shares the connection because the address
and credential are the same; a notifier would ask for both twice. The plugin returns the
folders the server cannot take now, so one busy library does not hold up others, and the host owns gathering, retries and giving up. Nothing
waiting is stored: a missed update costs only the wait for the server's own scan.
Jellyfin takes paths, as Sonarr's connection does, with an optional folder mapping.
Audiobookshelf gets a library scan, because its call for one path is silently ignored
for a library whose watcher is off.

## Policy, freshness and persistence

The initial age threshold is 60 days (editable 1–36500). Age means the newest
Jellyfin `DateCreated` among the title and its members, never premiere date;
missing/future dates prevent candidacy. Require at least one managed local file.
Size means sum of distinct recorded paths, labelled **size on disk** as in the
library (first labelled *recorded file size*; renamed 2026-11-03, see
DESIGN.md), not reclaimable space; hardlinks can share storage. Movie, series and anime presets
are host-filtered before pagination; “series” excludes the separate anime preset.

One scan freezes connector configuration identity and threshold. Persist domain
scan and generic job atomically, then schedule; an identical active request joins,
a different threshold for that connector conflicts. Persist all review rows and
terminal scan state atomically; no partially fetched scan becomes eligible.
Unexpected exceptions become a sanitized failed scan. Startup marks unfinished
scans interrupted, never replays network work; explicit Scan creates a new attempt.
No cancellation or external-write contract is added. Shutdown drains jobs before
closing storage. The bundled adapter has bounded I/O; trusted third-party code
remains in-process with no universal forced-termination guarantee.

Snapshots expire 24 hours after the earlier of scan start or provider observation;
an already stale provider snapshot is refused. A changed/removed/disabled connector,
removed target or changed local file inventory invalidates the row on read.
Read-time staleness cannot be reported as an eligible candidate. Failed or running
new scans expose their state without silently presenting earlier candidates as
fresh. Historical scan receipts remain available. Exclusions are persistent local
target identities, applied at read time across scans and connector instances;
toggling one never touches the library or media server.

## Frozen native API for this slice

Plugin instance endpoints follow the existing pattern under `/api/v1/media-servers`
with operation IDs list/add/update/remove/testMediaServer(s); `/plugins` accepts
`kind=media-server`.

- `POST /api/v1/cleanup/scans` accepts `{instance_key, age_days:60}` and returns
  202 `CleanupScanResponse` (repeat active requests join).
- `GET /api/v1/cleanup/scans` returns `{scans:[CleanupScanResponse]}` newest first,
  bounded to 20; `GET /api/v1/cleanup/scans/{scan_id}` reads a retained receipt.
- `GET /api/v1/cleanup/candidates` requires `scan_id`; accepts `preset` default
  `all` (`all|movies|series|anime`), `status` default `candidate` (`all` or a row
  status), `sort` default `title` (`title|age|size`), `direction` default `asc`
  (`asc|desc`), `offset` default 0 and `limit` default 50 (1–100). Returns
  `{scan,items,total,offset,limit}`. Filtering and stable ordering precede slicing.
- `PUT /api/v1/cleanup/exclusions` accepts `{target:{owner,key},excluded:boolean}`
  and returns the same shape. Idempotent; persists independently of scan rows.

Scan response fields: `id:string`, `instance_key:string`, `age_days:number`,
`state:queued|running|completed|failed|interrupted`, `job_id:number`,
`created:string`, `completed:string|null`, `expires_at:string|null`,
`user_count:number`, `message:string` (sanitized), `row_count:number`.

Candidate fields: `target:{owner,key}`, `title:string`,
`preset:movies|series|anime`, `status:candidate|excluded|protected|watched|young|unknown|unmatched|ambiguous|stale|unavailable`,
`reason:string`, `match_reason:string`, `external_id:string|null`,
`added_at:string|null`, `age_days:number|null`, `size_bytes:number`,
`file_count:number`, `excluded:boolean`. Host reasons describe current policy;
clients do not reconstruct eligibility. No secret/configuration is in receipts.

## UI and verification

Add a Cleanup review page linked from navigation. Configure/test the connector
through the existing Providers page's Media servers kind, linked from setup.
Choose connector and age, scan, poll durable state, then filter/sort/paginate
results and persist exclusions. Default view contains eligible candidates;
All results explains watched, protected, unknown, unmatched and excluded titles.
Show the all-account scope, snapshot freshness, Date added to Jellyfin, recorded
size caveat and review-only boundary. Phone rendering and keyboard actions use
existing components. A failed scan remains visibly failed after reload. Starting
a scan immediately hides prior candidates; a lost start response shows an
unconfirmed outcome while durable receipts are reconciled, without automatically
retrying the mutation. Changing the selected scan or connector resets pagination;
exclusions cannot strand the review beyond its last page.

Fake HTTP and provider tests cover paging, auth, redaction, restricted users,
partial viewing, keep protection, movie/series/anime matches, ambiguity, age
boundaries, stale/configuration drift, exclusions, restart and pagination.
Assert zero destructive calls. Browser tests use a disposable local Jellyfin
fixture, connection setup, scans, filtering/exclusions and failed-scan recovery.
Real Jellyfin installation qualification is a separate evidence limit.

## Alternatives and consequences

An optional metadata-provider history capability couples discovery to activity
and weakens the public contract. Title/path heuristics risk false matches.
Per-user opt-in could hide another household member's history; all accounts is
the conservative first contract. A general rule builder, automatic cleanup,
collection publishing, Plex/Emby adapters and a plugin worker platform are deferred.
Primary upstream evidence is linked in the delivery report after pinned-version
verification; lack of retained play state never proves a title was never watched.
