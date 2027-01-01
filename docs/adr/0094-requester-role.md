# ADR-0094: a requester role that asks for titles

- Status: accepted; implemented
- Date: 2026-12-29
- Scope: asking for titles by people who may not see the library
- Amends: [ADR-0054](0054-user-accounts-and-built-in-roles.md)
- Design: [requester role](../superpowers/specs/2026-12-29-requester-role-design.md),
  [#106](https://github.com/solarr-app/solarr/issues/106)

## Context

A household member should be able to ask for a title and follow what became of
it, without another request application and without being able to browse the
library.

## Decision

- **A separate area.** The role holds one permission, `requests.own`, which no
  other route accepts. What it may call is under `/api/v1/requests` with models
  of its own, so a feature added later is hidden until someone includes it. A
  test calls every native route as a requester.
- **Nobody else holds that permission,** Admin and the API key included, and it
  needs a signed-in account. `requests.view` lists everyone's requests.
- **One write.** The source is asked first, with no lock held. Permission,
  limit, the title, its monitoring and the rows then change in one host write.
  What is complete is refused as already available before the limit is looked
  at. Whatever else the held title rules out, such as one that is ambiguous,
  numbered differently or being removed, is refused uncounted, with the same
  answer for all of them.
- **The admin chooses where titles go**, one root folder and quality profile per
  media type. A variant its module names, anime of TV, may have a pair of its
  own; it decides only where a new title is added.
- **Plain columns.** A request keeps the title's owner and key, not a foreign
  key to its row, which every refresh replaces. It also keeps the source ids,
  title and year, so a removed title can still be named.
- **Refuse rather than guess.** Ids decide which title is meant; name and year
  never do. A refusal gives a code and a fixed sentence, the log the reason.
- **Statuses are not stored.** They are read from library, download and import
  state each time.
- **Available is shown, the library is not.** Search and title pages say whether
  a title or season has its files, as Seerr does: hiding it made people spend
  requests on what was already there, and requesting a title told them anyway.
  They never answer an address, folder, profile or person, nor list what is held.
- **Apart from the library's caches.** What requesters look up is cached apart,
  the posters within 256 MB, so they cannot fill the library's caches.
- **Beta behind a host switch.** `requests.enabled` starts off on new and
  upgraded hosts alike. While off, every `/api/v1/requests` route except
  `GET`/`PUT /api/v1/requests/enabled` refuses with 403 (`requests_off`) after
  its permission check, no account can be made a Requester, and existing
  Requesters keep their data and session while seeing only that requests are
  switched off. *(Amended 2027-01-01: `requests_off` now applies to Requesters
  only.)*

## Alternatives considered

- **Filtering the existing pages** for this role. Over 80 routes, and each later
  one, would need filtering, and one missed shows files, folders or activity.
- **A private switch per root folder**, to keep "available" to folders everybody
  may open. Not built: the admin already chooses where requested titles go, so it
  concerns only titles held elsewhere before. Wait for someone who needs it.
- **A tag per person.** Tags hold no dates or limits, and everybody who reads
  the library sees them.

## Consequences

- The role has pages and models of its own to keep.
- A title in a folder that not everybody may open in the media server reads
  "available" to all. Linked media server accounts could answer per person later.
- The Sonarr and Radarr compatible APIs are unchanged.

## Amendment (2026-12-30): feeds to browse

People ask for what they know of, so a Requester can now browse what a source
lists as trending, popular, coming soon or top rated, and read a title's
seasons, episodes and release dates before asking.

- **Still the source's list, not the library's.** A feed holds what the source
  lists for everybody. Its titles carry the marks a search result does: how much
  is there, and where the reader's own request stands. "Hide available" leaves
  out, in the browser, what is marked available. A title held without files has
  no mark, here as in search.
- **The same fence.** The new routes are under `/api/v1/requests`, need
  `requests.own` and are refused while requests are off. Answers are cached
  apart, and backdrops share the posters' 256 MB
  ([ADR-0038](0038-host-owned-artwork.md)).
- **A title found at one source is asked for at another.** TMDB lists series,
  but the series sources know their episodes. The host asks TMDB for the title's
  other ids and reads it from the source that serves one of them, for the page
  and for the request alike. Of TMDB's answer only a missing backdrop or trailer
  is added; ids are never merged. With no match the title can be read about but
  not requested.
- **A feed that fails is said so**, by media type, and does not hide the others.
  A source that offers no feeds can still be searched.

## Amendment (2026-12-31): removing requests

Requesters and admins can remove recorded requests (`DELETE /api/v1/requests/{request_id}`).

- **Record-only soft delete.** Removal stamps `cancelled_at` on the request row
  and hides it from lists, calendar entries and title/Discover badges, while
  leaving the library title, monitoring, searches and downloads untouched.
- **Limits are not refunded.** `counted_since` still counts soft-deleted rows,
  while `ix_requests_title` is narrowed to active rows so a title or season can
  be requested again later under the usual rules.
- **Same privacy boundary.** `requests.view` (Admin / API key) may remove any
  active request; `requests.own` (signed-in Requester) may remove only their
  own, receiving the same `404` for another user's id as for a nonexistent id.

## Amendment (2026-12-31): title exploration and person pages

Requesters can explore connected titles and people from a title page through
three routes under `/api/v1/requests`, behind the same `requests.own` /
`requests.view` fence and `requests_off` guard:

- `GET /api/v1/requests/titles/{kind}/{namespace}/{value}/explore` returns
  on-demand cast, crew, collection/book-series entries, recommendations,
  similar titles, and extra details/external links, keeping `readRequestableTitle`
  and stored library metadata unchanged. Related titles are filtered to enabled
  and allowed media kinds and annotated with availability and request status.
- `GET /api/v1/requests/people/{namespace}/{value}` and `/image` restrict
  eligible `person:<namespace>` providers to those whose manifest covers at
  least one enabled and allowed media kind for the signed-in reader, returning
  `404` with zero outbound requests otherwise. When a reader has no eligible
  person provider (for example zero allowed kinds viewing a past request),
  cast/crew entries omit `namespace`, `value` and `has_image`.
- Answers use the requester-isolated 10-minute `AnswerCache`, and portraits
  share the 256 MB requester artwork cache ([ADR-0038](0038-host-owned-artwork.md)).

## Amendment (2027-01-01): Requester-only `requests_off` gate and split Frontend surface

The host switch `requests.enabled` (**Household requests**) now gates Requester
accounts, automatic external Requester sign-in, and weekly limits without
locking operators out of **Discover** or `/requests`:

- **Requester-only `requests_off`.** `_RequestsRoute` /
  `_when_requests_enabled` runs each route's auth dependency first and refuses
  with `403` (`requests_off`) only when `principal.allows("requests.own")` and
  `requests.enabled` is off. `RequestService` repeats that same check inside
  its submit and remove write transactions so a concurrent switch-off cannot
  race past the route guard.
- **Operators browse without defaults.** `admin`, `editor`, and `viewer`
  (`discover.browse`, see [ADR-0054](0054-user-accounts-and-built-in-roles.md))
  may browse all enabled media types on `/discover` even when Household
  requests is off or default add destinations are unset. `GET
  /api/v1/requests/remaining` returns `can_request: false` for Viewers and
  `true` for Admins, Editors, and Requesters.
- **Always-visible defaults.** **Default add destinations** stays visible in
  Settings → General regardless of the Household requests toggle, so operators
  can configure destinations for Discover adds and future Requester accounts.
- **Separate `/discover` and `/requests` routes.** `/discover` hosts the
  discovery home, search, title pages (`/discover/{kind}/{namespace}/{value}`),
  and person pages (`/discover/people/{namespace}/{value}`). Bare `/requests`
  opens the requests list (**My requests** for Requesters and Editors,
  **Requests** for Admins). Clicking a row in Admin's `/requests` list opens
  its Discover page inside the Frontend shell, with a secondary **Library**
  link for held titles.

## Amendment (2027-01-01): operator request overrides and unified Discover intake

To fold `/add` into `/discover` without relaxing the Requester privacy boundary,
operator intake reuses `/api/v1/requests` alongside dedicated `LibraryRead`
resolution endpoints:

- **Operator-only overrides on `POST /api/v1/requests`.** Optional
  `root_folder`, `profile`, `minimum_availability`, and `numbering` fields are
  validated before any provider lookup (`422` for unknown values or wrong
  quality domain) and apply only when creating a new library title. Requesters
  (`requests.own`) sending any override field are refused with `403`, both
  before provider lookup and again inside `RequestService._record` in case the
  account's role changed mid-flight.
- **`GET /api/v1/requests/defaults` opened to `LibraryManage`.** Admins and
  Editors may read configured defaults so the compact Add modal on `/discover`
  pre-fills destinations; `PUT /api/v1/requests/defaults` remains
  `SettingsManage` (Admin / API key only). Viewers and Requesters remain
  refused (`403`).
- **Held-title-without-defaults exception for operators.** Inside
  `RequestService._record`, operators (`library.manage` / `requests.view`) call
  `find_held()` before checking defaults, so adding or monitoring an already-held
  title succeeds even when defaults are unset (unheld titles still refuse with
  `not_set_up`). Requesters (`requests.own`) continue checking defaults before
  `find_held()` and remain library-free.
- **`LibraryRead`-only resolution endpoints.** `GET /api/v1/library/resolve`
  and `POST /api/v1/library/resolve/batch` (bounded to 50 items, local DB only
  with zero outbound provider calls) sit strictly behind `LibraryRead` (`403`
  for Requesters).
