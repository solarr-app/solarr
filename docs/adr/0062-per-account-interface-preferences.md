# ADR-0062: Per-account interface preferences

Status: accepted (2026-10-11); the explicit Library default layout (its
prompt and Preferences choice) is replaced by remembered views in
[ADR-0068](0068-remembered-page-views.md), which keeps the storage contract. Findings: layout-defaults R01 (choose and reuse a default library layout) and
walkthrough R05 (the chosen layout is never remembered, and there are no UI settings).

## Problem

The Library layout (posters, list, table) lived only in the URL. A visit
without a `view` parameter fell back to posters, so a reader who prefers the
table chose it again on every visit. The maintainer decided (2026-10-11) that
interface preferences are saved **per user account on the host**, so they
follow a person across browsers and devices. Appearance (theme, density) and
the sidebar fold stay per browser: they are properties of a screen, not of a
person.

Upcoming work needs the same home: library layouts store per-layout view options
(table column order and visibility, the facts under list rows and posters,
poster size) and activity notices store mute options. The storage contract has
to take those without a migration per preference.

## Decision

### One versioned document per account

Table `user_interface_preferences` (migration `0035`): `user_id` (primary key,
foreign key to `users.id`, `ON DELETE CASCADE`), `document` (JSON text) and
`updated_at`. No row means every preference takes its built-in default, so
existing accounts need no backfill. Removing an account removes its document.

The document today:

```json
{"version": 1, "library": {"default_layout": "table"}}
```

`default_layout` is `poster`, `list`, `table` or `null` (not chosen). Later
preferences are new keys under their surface: `library.views.table.columns`,
`library.views.poster.size`, `notices.muted` and so on. Adding an optional key
keeps `version: 1`; changing what an existing key means bumps the version.
Today a stored document whose version is not 1 reads as the defaults. A
version 2 must therefore add an upgrade path in `solarr.preferences` that reads
version 1 documents into the new shape; without one, the bump would silently
reset every account's preferences.

### Merge-patch writes, validated as a whole

A write is a **JSON merge patch** (RFC 7386) of the document: a key the patch
omits keeps its saved value, a key set to `null` is cleared back to its default,
and nested objects merge key by key. Read, merge and write run in one critical
section on the host. This is the rule for every later preference too: **each control
patches only the keys it owns.** Two
surfaces saving different keys, or two tabs, cannot overwrite each other's
choices, and an older client bundle that does not know a newer key cannot
remove it by omission.

The host is the only writer. It validates the patch against the known keys and
then the **merged document as a whole** against this version's strict model,
and **rejects unknown keys** (422) at the top level and inside each section;
nothing is saved when either check fails. The answer is the whole merged
document. A misspelt key that was accepted would be stored and never
read, which is worse than a refusal the client sees at once. Preserving unknown
keys would also let any client park arbitrary data in an account.

A stored document is read **tolerantly**: a key or value this version does not
know (for example after rolling back from a newer Solarr), unreadable JSON or a
different version reads as the built-in defaults for what cannot be read. An
unreadable preference must never stop an account from signing in. The next
write replaces the document with one this version understands. That loses a
newer version's keys after a rollback, which is accepted: downgrades are not a
supported path, and nothing lost is more than a display choice.

### Native API, scoped to the caller

- `GET /api/v1/session/preferences` answers the signed-in account's document.
- `PATCH /api/v1/session/preferences` merges a JSON merge patch (sent as
  `application/json`) and answers the whole saved document.
- `GET /api/v1/session` (and every session answer) carries the same document
  as `preferences`, `null` for a principal that is not an account.

No route names an account: the session's own principal is the only one a
caller can reach, so one account cannot read or change another's preferences.
Both routes need a signed-in **account** (`users_only`): every role, the viewer
included, edits its own; the API key and the setup session have no account and
are refused with 403. Cookie writes pass the existing Origin check. A write
for an account removed between authentication and the save answers 401, not a
server error.

### The Library default

> Superseded by [ADR-0068](0068-remembered-page-views.md): `default_layout`
> now holds the layout last chosen in the Library; the prompt and the
> Preferences choice described below were removed.

The web client reads the document from the session it already loads before
drawing any page, so the Library draws the saved layout first, with no request
of its own and no layout flash. Resolution is: an explicit `view` in the URL,
else the saved `default_layout`, else posters. An explicit `view` never changes
the saved default. A bare Library link (sidebar, home redirect, any page's
"Library" link) therefore means "my default".

Settings → Interface chooses the default for any role. After a reader switches
layout in the Library to one that differs from their saved default, an inline
prompt offers to make it the default and points to Settings → Interface.
Declining keeps the switch temporary (it lives only in the URL). Each layout is
offered at most once per browser tab session, answered or not (DESIGN.md
records the rule).

ADR-0063 added `notices.muted`: the routine activity notices the reader
silenced, a list of `grabbed` and `imported` (default `[]`; `failed` is refused,
see [ADR-0063](0063-background-activity-notices.md)).

## Alternatives

- **Browser storage** (as appearance does): rejected by the maintainer; a
  default chosen on the laptop would not apply on the phone.
- **One column per preference on `users`:** every later preference would need a
  migration, and the account row would gain display concerns.
- **Key/value rows per preference** (like `host_settings`): per-layout column
  lists and mute sets are structured values; one document validated as a
  whole keeps them consistent and versionable.
- **A host-wide default:** a shared household would argue over one setting that
  is a matter of taste.

## Consequences

- The session payload grows by one small object; reading it costs one primary
  key lookup per session read.
- Library layouts and activity notices add keys to the document and its validators; they
  need no migration and no new route.
- Appearance and the sidebar fold remain per browser; moving them later would
  be a new key here plus a one-time import from browser storage.

## Amendment (2026-10-11): Library field catalog and view options

Walkthrough R06 (library views show and sort by too few properties)
asked for one Library field catalog that every layout draws from, sorts that
always cover the whole library, and view options saved per account.

### The catalog is the host's

`solarr.readmodel.LIBRARY_FIELDS` defines each Library field once: its id, its
`format` (`text`, `year`, `kind`, `count`, `flag`, `bytes`, `date`, `instant`,
`rating`, `path`), whether the host can **sort** the whole library by it,
whether it is a **filter**, and the direction a fresh sort starts from
(`descending_first`: the largest size or the latest airing first).
`GET /api/v1/library/fields` answers it. The fields are title, year, media
type, items, files, missing, monitoring, size on disk, quality profile,
status, network or studio, release or next airing, last aired or released,
rating, path and added.

`GET /api/v1/library` carries every value on each row, from a fixed number of
set-based reads (one metadata read for the whole library, without episode
catalogs; one read of profile assignments and profiles). It accepts any
sortable field as `sort`, orders the whole library before paging, puts unknown
values last in either direction, and keeps title order among equal values. Any
other `sort` is refused with 422. The page-only sorts and their `*` note are
retired.

`descending` is optional. Stated, it is the direction for every field, so
`sort=missing&descending=false` now means fewest missing first. Omitted, the
field's `descending_first` applies, which keeps a link or script written before
the catalog that asked `sort=missing` alone on "most missing first". The same
rule makes a bare `sort=added` newest first, where it used to be oldest first;
the client always states the direction, and its own URL reading keeps an old
`/library?sort=missing` link most missing first and every other old link
ascending.

Size on disk counts each file once: a multi-episode file is one file row per
episode, so rows naming the same path count the largest stated size once, as
the cleanup review totals a target. A rating is the first the provider states,
on the plugin contract's 0–10 scale (`MetadataRating`); a 0 from 0 votes (an
unrated, often unreleased, movie) is unknown rather than the lowest rating,
while a provider that states no votes is read by its value.

Three fields mean different things by media type. A media module states them
through `LibraryFactsModule.library_facts` (`solarr.media.presentation`), so
core reads no kind:

- **Network or studio**: a series' network, a movie's studio.
- **Release or next airing** (`release`, soonest first, "what is next"): a
  series' next airing, the earliest monitored episode dated today or later
  (Sonarr's `SeriesStatisticsRepository.NextAiring`); a movie's release date
  for its minimum availability (Radarr's `Movie.GetReleaseDate`, shared with
  the availability gate of ADR-0060) while it is today or later.
- **Last aired or released** (`aired`, latest first, "what came out
  recently"): a series' previous airing, the latest monitored episode dated
  before today (Sonarr's `PreviousAiring`, `MAX(AirDateUtc)` of monitored
  episodes before now); a movie's same release date once it has passed.

Unmonitored episodes count for neither airing, as upstream. Episode air dates
are stored to the day, so "now" is today and an episode airing today is the
next airing all day; upstream compares the air time. Upstream was checked on
2026-10-11.

The client keeps a static list of the field ids it has words and formatting
for, and draws the intersection with the host's catalog: a field the host adds
before the client knows it is left out rather than drawn without a label, and
sortability always comes from the host.

### View options in the document

The document gains `library.views` (still `version: 1`; every key optional):

```json
{"version": 1, "library": {"default_layout": "table", "views": {
  "table": {"columns": ["size", "year", "profile"]},
  "list": {"facts": ["release", "rating"]},
  "poster": {"facts": ["network"], "size": "large"}}}}
```

`columns` is the table's shown columns in order after the title, which every
layout always draws; a field left out is hidden. `facts` are the facts under
the title in list rows and posters, in order. `size` is `small`, `medium` or
`large`. `null` (or absent) is the built-in choice; an empty list is a choice
of nothing. Writes refuse an unknown field id, `title`, a repeated id or an
unknown size (422). A stored list reads tolerantly: ids this version does not
know are dropped and repeats are kept once; a non-empty list naming no id this
version knows reads as unsaved (the built-in choice), since the reader never
chose an empty layout. Each Options control patches only its own layout's
keys, so saving the poster size never rewrites the table's columns. Saves run
one at a time in the order made, and only the last to settle writes the
session's copy, so an earlier answer or refusal never undoes a later choice.
A link's `hidden` columns change what the page draws, not the saved set:
Options always edit the saved columns, and choosing there drops the link's
override.

## Amendment (2027-01-01): version 2 preferences document and v1 upgrade

`PREFERENCES_VERSION` is bumped from `1` to `2` because `shell.start_page`
changed its meaning: `"requests"` is replaced by `"discover"`, and `null` now
means **Automatic** instead of always opening the Library (see
[ADR-0068](0068-remembered-page-views.md)).

- `solarr.accounts.preferences._upgrade_document` upgrades stored `version: 1`
  documents into `version: 2` on read, rewriting `shell.start_page: "requests"`
  to `"discover"` while preserving every other preference (`library`, `pages`,
  `display`, `notices`, and other `shell.start_page` values).
- Unrecognized versions or malformed JSON still fall back tolerantly to
  built-in defaults so a preference document never blocks sign-in.
- `GET /api/v1/session` also exposes `setup_complete: bool`, computed locally
  from the five readiness prerequisites without outbound calls, so the browser
  resolves Automatic landing from the session read alone.
