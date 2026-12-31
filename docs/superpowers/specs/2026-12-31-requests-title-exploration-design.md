# Requests title exploration and person pages: design

Status: approved 2026-12-31
Date: 2026-12-31
Builds on: [ADR-0094](../../adr/0094-requester-role.md), [ADR-0038](../../adr/0038-host-owned-artwork.md), [DESIGN.md](../../../DESIGN.md), [requests discovery and detail design](2026-12-30-requests-discovery-and-detail-design.md), [requests shell design](2026-12-31-requests-shell-design.md)

## Intent

Turn `/requests/$kind/$namespace/$value` from a leaf title detail view into a connected exploration hub so household members can jump effortlessly between titles, franchises/book series, recommendations, and people (actors, directors, creators, authors, narrators) — while keeping vertical height compact via horizontal scroll strips alongside potentially long season lists.

### Goals

- Add horizontal scroll shelves to the Requests title page: **Cast & Crew**, **Collection / Book Series**, and **More like this** (Recommendations / Similar), plus a compact **Details** panel (tagline, original title/language/country, movie budget/box office, external links).
- Add dedicated **Person pages** (`/requests/people/$namespace/$value`) inside `RequestsShell` with portrait, collapsible biography/facts, external links, and a filterable/sortable credits grid carrying availability and request-status badges.
- Support Movies (TMDB), Series (TMDB including `/find` fallback for TVmaze/TVDB series, plus TheTVDB and TVmaze cast/person fallbacks), and Audiobooks (Audible authors/narrators, similar titles, and book series).
- Keep Discover's Quick-Inspect and hover prefetch fast by loading exploration data on demand.

### Non-goals

- Clickable genre, network/studio, or keyword Discover filters (separate follow-up slice).
- Changing the admin Library detail page (`/library/$owner/$key`) or Discover's Quick-Inspect drawer.
- Storing cast, recommendations, or collections inside SQLite `TargetMetadataStore` / `MetadataResult`.
- Extra video galleries (clips/featurettes) beyond the existing click-to-load trailer.

### Anti-goals

- Any third-party image requests from the browser (violates ADR-0038).
- Exposing disallowed or disabled media kinds, library paths/profiles/files, unrequested held titles without files, or another user's requests (violates ADR-0094).
- Above-the-fold layout shift in `TitleStage` when exploration data finishes loading.
- Media-type conditionals (`if is_tv:` / `if kind == "series":`) in core engine / `RequestBrowser` / `MetadataProviderService`.
- Document-level horizontal overflow at any viewport (320px–1440px) or visible raw provider/internal IDs.

## Approaches considered

1. **Approach A — On-demand Explore Endpoint + Dedicated Person Endpoint (Chosen):** Keep `readRequestableTitle` untouched for Quick-Inspect and hover prefetch speed, and keep SQLite library metadata lean. Add `/explore` and `/people/{namespace}/{value}` (plus `/image`) under `/api/v1/requests`, backed by optional plugin capabilities and cached in the requester's isolated 10-minute `AnswerCache`.
2. **Approach B — Separate Per-Section Endpoints with Scroll-Triggered Lazy Loading:** Split into `/credits`, `/collection`, `/recommendations`, `/people`. Rejected because it multiplies API/SDK/contract routes and splits TMDB's single batched `append_to_response` request into multiple round-trips.
3. **Approach C — Bundle Everything into `readRequestableTitle`:** Rejected because every Quick-Inspect tap and hover prefetch on Discover would fetch and badge dozens of related titles, slowing Discover and burning upstream API rate limits.

## User experience and layout

### 1. Enriched media item page (`/requests/$kind/$namespace/$value`)

```text
[ ‹ Back to <Title / Person / discovery>              4 of 5 left this week ]

┌───────────────────────────────────────────────────────────────────────────┐
│  [ Backdrop ]                                          [ ▶ Watch trailer ]│
│  ┌────────┐  Title (Year)                            ┌──────────────────┐ │
│  │ Poster │  Movie · PG-13 · 2h 46m · 8.2 ★ ...      │  Request movie   │ │
│  │        │  Sci-Fi, Adventure · Part of Dune ↓      └──────────────────┘ │
│  └────────┘  Overview paragraph...                                        │
└───────────────────────────────────────────────────────────────────────────┘

[ Seasons & Episodes (series) / Release Dates (movies) / Edition Details (audiobooks) ]

── Cast & Crew ─────────────────────────────────────────────── [ ‹ ] [ › ] ──
Directed by Denis Villeneuve · Written by Jon Spaihts  (links → Person page)
┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐  →
│2:3 Port│ │2:3 Port│ │2:3 Port│ │2:3 Port│ │2:3 Port│ │2:3 Port│
└────────┘ └────────┘ └────────┘ └────────┘ └────────┘ └────────┘
Timothée   Zendaya    Rebecca    Josh       Austin     Florence
Chalamet   Chani      Ferguson   Brolin     Butler     Pugh
Paul Atr.             Lady Jess. Gurney     Feyd-Raut. Princess I.

── Part of Dune Collection ─────────────────────────────────── [ ‹ ] [ › ] ──
┌──────────┐ ┌──────────┐ ┌──────────┐
│ [Avail.] │ │[Viewing] │ │          │
│  Poster  │ │  Poster  │ │  Poster  │
└──────────┘ └──────────┘ └──────────┘
Dune         Dune: Part   Dune:
2021 · 7.8★  Two          Messiah
             2024 · 8.2★  2026

── More like this ───── [ Recommended | Similar ] ──────────── [ ‹ ] [ › ] ──
┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐  →
│ [Avail.] │ │          │ │ [Req.]   │ │          │ │          │
│  Poster  │ │  Poster  │ │  Poster  │ │  Poster  │ │  Poster  │
└──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘
Blade Run.   Arrival      Interst.     Ex Machina   Foundation
2017 · 7.6★  2016 · 7.6★  2014 · 8.4★  2014 · 7.6★  2021 · 7.8★

── Details ──────────────────────────────────────────────────────────────────
Tagline          Long live the fighters.
Original title   ... (only when different from title)
Language         English              Country     United States
Budget           $190,000,000         Box office  $714,600,000
Links            IMDb ↗ · TMDB ↗ · Official site ↗
```

- **Zero CLS above the fold:** `TitleStage`, `SeasonGuide`, `ReleaseDates`, and `EditionDetails` stay driven by `readRequestableTitle`. Everything from `/explore` mounts below them; audiobook author/narrator names become clickable `<Link>`s in place once allowed person links arrive.
- **Horizontal scroll strips (`HorizontalStrip`):** Each exploration section sits inside `<Panel isFlat>` with native horizontal scrolling (`overflow-x-auto`, `snap-x snap-proximity`, edge-bleeding on phones without causing document horizontal overflow) and left/right icon step buttons in the panel header on overflow (`prefers-reduced-motion` disables smooth scrolling). Cards are real `<Link>` elements.
- **Cast & Crew:** Key crew appear as a concise linked line above the cast portrait strip (up to 20 cast cards, 2:3 portrait with initials fallback). Audiobooks link authors/narrators inline rather than rendering empty headshot cards.
- **Collection / Book Series (`#collection`):** Ordered entries with availability/request badges; the currently viewed title stays in sequence with `aria-current="page"` and an accent ring. The collection label in `TitleStage` jumps to `#collection` when entries exist.
- **More like this:** Shows a `Recommended | Similar` pill switch (`RadioGroup variant="pills"`) when both lists are non-empty; renders the lone list without a switch when only one exists; omits the panel when both are empty.
- **Details:** Plain `dl` definition list matching `EditionDetails` for tagline, original title (when different), original language, country, movie budget/box office (`> 0`), and validated external links (`IMDb`, `TMDB`, `TheTVDB`, `Audible`, `Official website` — never printing raw IDs).
- **Degraded state:** If `/explore` fails (`503`), the title page above remains fully usable and a compact retryable error notice renders below.

### 2. Dedicated person page (`/requests/people/$namespace/$value`)

```text
[ ‹ Back to Dune: Part Two ]

┌───────────────────────────────────────────────────────────────────────────┐
│ ┌──────────┐  Denis Villeneuve                                            │
│ │ 2:3 Port │  Directing · Born Oct 3, 1967 · Bécancour, Québec, Canada    │
│ │ (omitted │  IMDb ↗ · TMDB ↗                                             │
│ │ if none) │  Denis Villeneuve is a Canadian film director and writer…    │
│ └──────────┘  [ Show full biography ▾ ]                                   │
└───────────────────────────────────────────────────────────────────────────┘

── Credits (18) ─────────────────────────────────────────────────────────────
[ All | Movies | Series ]   [ All | Cast | Crew ]   [ Popular ▾ ]  [Hide avail.]

┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐
│ [Avail.] │ │          │ │ [Req.]   │ │          │ │          │
│  Poster  │ │  Poster  │ │  Poster  │ │  Poster  │ │  Poster  │
└──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘
Dune: Part 2 Arrival      Blade Run.   Sicario      Prisoners
Director     Director     Director     Director     Director
2024 · 8.2★  2016 · 7.6★  2017 · 7.6★  2015 · 7.4★  2013 · 8.1★
```

- Lives inside `RequestsShell` (`staticData: { permission: 'requests.view', requester: true, titleKey: 'page.request.person' }`).
- Portrait is omitted cleanly when absent (e.g. Audible authors/narrators).
- Biography clamps to ~4 lines with a `Show full biography` / `Show less` toggle when long.
- Credits grid reuses `posterGridClass`, showing availability/request badges, role, year/kind, and rating. Filter/sort controls only appear when relevant; in `All` department view, duplicate `(kind, namespace, value)` entries merge into one card with combined roles.
- Router `HistoryState` carries optional `fromTitle` and `fromPerson` alongside `requests`, so the back link says `‹ Back to <Title>` / `‹ Back to <Person>` / `‹ Back to discovery`.

## Backend, plugin contract and API architecture

### 1. Plugin contract (`packages/plugin-api` + `src/solarr/plugins/{results,runtime}.py`)

Frozen `slots=True` dataclasses and optional protocols:
- `MetadataExternalLink(kind: str, url: str)`
- `MetadataExploreQuery(kind: MetadataKind, identifiers: tuple[MetadataIdentifier, ...])`
- `MetadataCastMember(identifier, name, character="", image_url="", episode_count=None)`
- `MetadataCrewMember(identifier, name, role, image_url="")`
- `MetadataCollectionDetail(title, identifier, overview="", items=())`
- `MetadataTitleExplore(cast, crew, collection, recommendations, similar, tagline, budget, revenue, external_links, original_title, original_language, original_country)`
- `MetadataPersonLookup(identifier: MetadataIdentifier)`
- `MetadataPersonCredit(candidate, department: Literal["cast", "crew"], role="", popularity=None)`
- `MetadataPerson(identifier, name, biography, known_for, birthday, deathday, place_of_birth, image_url, external_links, credits)`
- Protocols: `TitleExploreProvider.explore_title(request: MetadataExploreQuery) -> MetadataTitleExplore | None` and `PersonMetadataProvider.lookup_person(request: MetadataPersonLookup) -> MetadataPerson | None`.

### 2. Providers & capabilities

Capabilities: `explore:<kind>`, `recommendations:<kind>` (prioritized ahead of plain `explore:<kind>` providers without hardcoding provider names), and `person:<namespace>`.
- **TMDB (`_tmdb.py`, `tmdb.py`):** `explore:movie`, `explore:series`, `recommendations:movie`, `recommendations:series`, `person:tmdb`. Movies use `append_to_response=credits,recommendations,similar,external_ids` + best-effort `collection/{id}`. Series accept `tmdb` directly or fall back to `find/{id}?external_source=tvdb_id|imdb_id`, then `tv/{id}?append_to_response=aggregate_credits,recommendations,similar,external_ids`. Person uses `person/{id}?append_to_response=combined_credits,external_ids` (top 60 cast + 40 crew). Filters `adult=true` everywhere; uses bounded portrait sizes (`w185` cast, `w342` person hero) when `image_base_url` ends with `/original`.
- **TheTVDB (`_tvdb.py`, `tvdb.py`):** `explore:series`, `person:tvdb` — fallback cast/crew from `series/{id}/extended` (`characters`) and person/credits from `people/{id}/extended`.
- **TVmaze (`_tvmaze.py`, `tvmaze.py`):** `explore:series`, `person:tvmaze` — fallback cast/crew from `shows/{id}?embed[]=cast&embed[]=crew` and person/credits from `people/{id}` + `castcredits?embed=show` + `crewcredits?embed=show`.
- **Audible (`_audible.py`, `audible.py`):** `explore:audiobook`, `recommendations:audiobook`, `person:audible` — authors/narrators as crew (`audible:{region}:author:{name}` / `narrator:{name}`, `/` sanitized, length ≤ 256), best-effort `/sims` for similar audiobooks, best-effort series siblings via series ASIN `relationships` + batch `asins=` lookup; `lookup_person` queries `?author=` / `?narrator=` and returns `None` (`404`) when 0 audiobooks match.

### 3. Host services, security & native API

All three new routes live under `_RequestsRoute` (`RequestsUse`, `403 requests_off` when off), cached in the requester's isolated 10-minute `AnswerCache`:
- `GET /api/v1/requests/titles/{kind}/{namespace}/{value}/explore` (`exploreRequestableTitle`) — enforces `_described()` first, tries `recommendations:<kind>` providers before plain `explore:<kind>`, falls back to healthy providers on failure, returns `200` with `metadata`-derived facts/links when no explore provider exists or returns `None`, returns `503 source_unavailable` only when all tried explore providers fail, filters candidates to enabled+allowed kinds, omits `namespace`/`value`/`has_image` on cast/crew when no eligible person provider exists for the user, remembers artwork URLs in bounded LRUs (`PERSON_IMAGES_HELD = 2048`), validates external link URLs (`http`/`https` + host).
- `GET /api/v1/requests/people/{namespace}/{value}` (`readRequestablePerson`) — restricts eligible `person:<namespace>` providers to those whose manifest covers at least one enabled+allowed media kind for this requester (returning `404` with zero outbound requests otherwise), filters and annotates credits, remembers artwork URLs.
- `GET /api/v1/requests/people/{namespace}/{value}/image` (`readRequestablePersonImage`) — same-origin `image/*` (`Cache-Control: private`, 200/404/503) under ADR-0038, checking `_person_images` LRU behind the same namespace eligibility check, sharing the 256 MB requester artwork cache.

## Settled decisions from reviewer check

1. **TMDB `/find` fallback for series:** Passing the title's full identifier list into `explore_title` lets TMDB use `tmdb` directly when present and fall back to `/find` (`tvdb`/`imdb`) when opened from Search, My Requests, or a TVmaze-only setup.
2. **Strict media-kind isolation on `/people`:** A requester allowed only Movies gets `404` on `/people/tvdb/...` or `/people/audible/...` (no outbound calls), and a requester with zero allowed kinds viewing a past request sees cast/crew names as plain text rather than broken links.
3. **Explore failure semantics:** Healthy fallback providers rescue failing ones; if all tried explore providers fail, `/explore` returns `503` so the page offers a compact inline Retry below the hero.
4. **Audible empty person → `404`:** Unknown or 0-result author/narrator URLs return `404` instead of caching empty synthetic `200` pages.
5. **TVmaze crew credits + architecture test:** TVmaze fetches `crewcredits` alongside `castcredits` so crew links aren't dead ends, and `tests/test_architecture.py` excludes `src/solarr/builtins/` from the Sonarr/Radarr compat-literal scan so TVDB's native `seriesId` field isn't blocked.
