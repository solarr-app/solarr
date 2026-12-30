# Requests discovery feed and rich media item page: design

Status: approved 2026-12-30
Date: 2026-12-30
Builds on: [ADR-0094](../../adr/0094-requester-role.md), [ADR-0038](../../adr/0038-host-owned-artwork.md), [requester role design](2026-12-29-requester-role-design.md), [DESIGN.md](../../../DESIGN.md)

## Intent

Today, Solarr's Requests page (`/requests`) is only usable when a household member already knows the exact title they want to search for, and the request title page (`/requests/$kind/$namespace/$value`) shows only a poster, a short fact line, an overview, and plain season checkboxes. Compared to Seerr, requesters have no way to browse what is trending, popular, upcoming, or top-rated — and no way to read episode descriptions, see release schedules, or watch trailers before deciding what to request.

We want Solarr's requester experience to be **better than Seerr**: calmer, easier to scan, free of horizontal-carousel fatigue, unified across movies, series, and audiobooks, and genuinely thumb-friendly on phones — while staying unmistakably Solarr.

### Goals

- Turn `/requests` into a calm, fast, filterable **Discovery Feed** across all media types the requester is allowed to request (Movies, Series, Audiobooks), while keeping their own requests and weekly quota one tap away.
- Support rapid browsing without losing scroll position via a **Quick-Inspect Drawer** (right-hand panel on wide screens, bottom sheet on phones) with backdrop, click-to-load trailer, synopsis, and 1-click Request.
- Make mobile discovery effortless in the thumb zone: **sticky bottom dock** for Search and Filters, **swipeable horizontal feed tabs** with an obvious live sliding indicator, and bottom sheets for Filters and Quick-Inspect.
- Upgrade the **Media Item Page** (`/requests/$kind/$namespace/$value`) into an atmospheric **Stage Detail** view with same-origin backdrops, click-to-load trailers, interactive Season tabs with full **episode descriptions, air dates, and runtimes**, movie **release timelines** (Theatrical → Digital → Physical), and rich audiobook credits.
- Preserve every security, privacy, and isolation boundary from ADR-0094 and ADR-0038.

### Non-goals

- Approval workflows, request cancellation, notifications when available, or Jellyfin SSO (tracked separately in the requester role follow-ups).
- Cast/actor bios, crew filmographies, or "similar/recommended titles" rails (Solarr does not store or resolve person entities).
- Replacing or redesigning the Admin's `AllRequestsPage` (`requests.view`) or the Library's `/library/$owner/$key` management page in this slice (reusable UI primitives may be shared later).
- Auto-playing video trailers or loading third-party CDN images directly in the browser.

### Anti-goals (what makes this a failure)

- A requester can infer library paths, files, profiles, unrequested held titles without files, or another user's requests.
- Browsing discovery or opening a title page sends browser requests to TMDB, TVDB, Audible, or YouTube without an explicit user click to play a trailer.
- Stacked horizontal carousels that force sideways scrolling on desktop trackpads or bury filtering.
- Media-type conditionals (`if kind == "series":` / `if is_tv:`) leaking into core engine code.

## Constraints

- **Same-origin artwork & bounded backdrops (ADR-0038, amended):** Every poster and backdrop is fetched, cached, and served by Solarr (`/api/v1/requests/titles/{kind}/{namespace}/{value}/poster` and `/backdrop`) inside the requester's 256 MB artwork budget. Backdrops use bounded provider sizes (e.g. TMDB `w1280`, not `/original`) so they stay well under the 5 MiB limit and do not evict posters.
- **Privacy on trailers (new third-party CSP exception):** `content_security_policy()` adds `frame-src https://www.youtube-nocookie.com` only. `trailer_id` is strictly validated as a YouTube video key (`^[A-Za-z0-9_-]{11}$`) before interpolation. Zero third-party requests occur until the user explicitly clicks `Play trailer`.
- **Requester isolation (ADR-0094, amended):** All new endpoints live under `/api/v1/requests`, require `requests.own`, refuse with 403 `requests_off` when requests are disabled, use requester-only response models, and share the requester-isolated 10-minute `AnswerCache` and 256 MB artwork budget. Badged public discovery feeds + "Hide available" extend the existing search-availability rule (ADR-0094) to public trending/popular lists without exposing library paths, files, profiles, or unrequested held titles without files.
- **Design system (`DESIGN.md` & `tokens.css`, amended):** Use only Solarr semantic tokens across light, dark, and high-contrast themes. `DESIGN.md` is amended to allow restrained Spotlight and Stage backdrops specifically on the requester discovery/detail surfaces while keeping operator pages calm and poster-anchored. WCAG 2.2 AA contrast, keyboard reachability, and `prefers-reduced-motion` support are mandatory across all five `DESIGN.md` breakpoints (320, 390, 768, 1024, 1440).
- **Metadata provider boundaries:** Built-in TMDB serves movie metadata and (with this design) powers discovery for both movies and series/anime (since Solarr already ships a shared TMDB token). Series library catalogs and anime absolute numbering remain on TheTVDB/TVmaze — when a requester opens or requests a TMDB-discovered series, the host resolves its `tvdb_id` via TMDB's `external_ids` (matching how Seerr bridges TMDB discovery to Sonarr). Audible serves audiobook metadata and discovery. Discovery degrades gracefully if a configured provider does not implement discovery.

## Approaches considered

1. **Approach A — Curated Editorial Grid + Stage Detail:** One restrained Spotlight banner + filterable vertical poster grid + Stage Detail page with backdrop, click-to-load trailer, and inline Season/Episode Guide. Eliminates horizontal-carousel fatigue and fits `DESIGN.md`, but requires navigating away from the grid to inspect a title's overview.
2. **Approach B — Classic Streaming Rails (Seerr-style):** Full-bleed hero + stacked horizontal carousels (`Trending`, `Popular Movies`, `Popular Series`, `Upcoming`) + separate `My Requests` tab + blurred-backdrop detail with sticky sidebar. Familiar to Seerr users, but reintroduces sideways scroll fatigue, makes cross-filtering ("Hide available") awkward, and clashes with Solarr's calm visual language.
3. **Approach C — Editorial Grid + Slide-Over Quick-Inspect Drawer:** Filterable grid where clicking a card opens a quick-inspect drawer without losing scroll position, linking to the full detail page for episode guides. Fastest browsing loop, at the cost of maintaining both a quick-inspect summary and a full detail page.

### Chosen direction: Hybrid A + C (Responsive Editorial Grid + Quick-Inspect + Stage Detail)

Picked with the maintainer after comparing low-fidelity wireframes of all three approaches and validating a high-fidelity interactive prototype:
- **Media Item Page:** Approach A's Stage Detail layout.
- **Discovery Feed (wide screen ≥ 64rem / desktop):** Approach A's uncluttered single-row top bar, restrained Spotlight, single filter row, and vertical poster grid paired with Approach C's **right-hand Quick-Inspect Drawer** (closed until a card is clicked, or toggleable).
- **Discovery Feed (narrow / phone < 48rem):** Thumb-zone **sticky bottom dock** (Search + Filters button), **horizontal swipeable feed tabs** (`Trending`, `Popular`, `Coming soon`, `Top rated`) with an obvious live sliding indicator, and **bottom sheets** for both Filters and Quick-Inspect.

## User experience and interaction design

### 1. Discovery feed (`/requests`)

#### Desktop & tablet layout (≥ 48rem)
- **Single top bar:** Unified search input (`Search movies, series, audiobooks…`) + media-kind segmented control (`All`, plus each allowed & configured kind) + `My requests · N` toggle button.
- **Collapsible "My requests" panel:** Clicking `My requests · N` expands a compact panel above the feed listing the user's active/recent requests with status badges and their weekly remaining quota, plus a link/toggle to view the full requests table. Kept collapsed by default so discovery is front and center.
- **Restrained Spotlight (hidden while searching):** One wide featured card from the top trending result rendered directly from `RequestCandidateResponse` (no eager per-card `lookup()` fan-out on page load — *our call*): subtle host-proxied backdrop scrim, 2:3 poster, availability/request badge (if any), title + year, rating, 2-line overview, `Inspect & request` primary button (which opens Quick-Inspect or the detail page, where full genres/network/trailer hydrate on demand), and manual prev/next pagination dots (3–5 items, no auto-advance).
- **Single filter row:** Feed pills (`Trending`, `Popular`, `Coming soon`, `Top rated`) on the left; `Hide available` toggle + compact weekly quota summary on the right (showing the active kind's quota when filtered, or a compact per-kind breakdown such as `Movies 5/5 · Series 4/5` under `All`).
- **Responsive poster grid:** Auto-filling 2:3 poster cards (using existing `--spacing-poster-card-*` tokens) with `Load more` pagination (`page` / `has_more`).
  - Top-left corner status badge appears **only** when the title has a meaningful state (`Available` from title-level holding only, `Downloading` / `Searching` / `On hold` / `Requested`, or `1/2 seasons`) — unrequested titles stay visually quiet.
  - Below each poster: title (clamped to 2 lines), and one muted tabular line with `year · kind` on the left and `rating ★` on the right (when rated).
- **Quick-Inspect Drawer & Bottom Sheet (all viewports):**
  - At **≥ 64rem (desktop):** Clicking a poster card opens a right-hand non-modal side panel (~280–320px) beside the grid without losing scroll position.
  - Below **64rem (tablets including 768px, and phones):** Clicking a poster card opens an owned `frontend/src/ui` **Bottom Sheet** dialog (`Escape` closes, focus trapped & restored) so 48rem–64rem tablet layouts never squeeze the grid.
  - Displays backdrop banner with `Watch trailer` pill (when available) and close (`✕`) button, media kind, availability/request badge, title, year, rating, runtime, studio/network, genre chips, overview, 1-click Request (or `Can't be requested yet` when a TMDB-discovered series lacks a `tvdb_id`), and `Full page & episode guide` link.

#### Mobile layout (< 48rem)
- **Minimal top header:** Page title (`Discover`), compact quota subtitle (`4 of 5 left`), and `My requests · N` button (opens a bottom sheet or inline view of the user's requests).
- **Swipeable feed tabs (obvious affordance):**
  - Directly under the header sits a full-width underlined tab bar (`Trending`, `Popular`, `Coming soon`, `Top rated`) with a **live sliding amber underline indicator** that tracks horizontal swipe progress in real time.
  - The feed panes sit in a horizontal scroll-snap pager (`scroll-snap-type: x mandatory`, `overflow-x: auto`) so swiping left/right smoothly flips between the four feeds; tapping any tab button scrolls smoothly to that pane.
  - **Discoverability cue:** On first visit (before the user has swiped once, persisted in local storage), a quiet inline hint sits beneath the active tab header (e.g. `Swipe left for Popular ›`) and disappears once swiped. Under `prefers-reduced-motion: reduce`, tab transitions snap immediately without motion.
- **2-column poster grid** with generous bottom padding (`~76px`) so the last row clears the sticky dock.
- **Sticky thumb-zone bottom dock:** Anchored above the safe area (`env(safe-area-inset-bottom)`), containing:
  - Search input (`Search titles…`) — typing/submitting switches to search results immediately.
  - `Filters` button with active filter count badge — opens the **Filter Bottom Sheet** (Media type pills + `Hide available` switch).
- **Bottom-Sheet Quick-Inspect:** Tapping any poster card opens a bottom sheet with drag handle, backdrop + trailer pill, status badge, title/meta, overview, and two side-by-side buttons: primary Request action + `Episodes & info` (navigates to the Media Item Page).

#### Search & URL state
- URL query parameters capture `kind`, `feed`, `query`, and `hideAvailable` so Back, reload, and shared links restore the exact discovery or search state.
- When `query` is non-empty, the Spotlight and feed pager yield to the search results grid (preserving the same poster cards and Quick-Inspect behavior) with a clear `Back to discovery` / clear-search control.

### 2. Media item page (`/requests/$kind/$namespace/$value`)

Reached via `Episodes & info` / `Full page & episode guide` from Quick-Inspect, from `My requests`, from Calendar, or directly by URL.

- **Back link & quota header:** `‹ Back to discovery` (restoring prior route search state) and weekly remaining quota for this media kind.
- **Atmospheric Backdrop Stage:**
  - Full-width backdrop banner (`GET /api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop`) fading smoothly via linear gradient into `--solarr-surface-raised` so contrast holds in light, dark, and high-contrast themes. When a title has no backdrop, renders a subtle `--solarr-accent-surface` top band instead.
  - Top-right of banner: `Watch trailer` button (shown only when `trailer_id` is present).
  - Overlapping 2:3 poster (`shadow-overlay`), `h1` title + year, structured facts line (media kind, certification, runtime, rating + vote count, status, network/studio), genre chips, holding badge, and readable prose overview (`max-w-prose`).
  - **Primary Request CTA in the hero:** For whole titles (movies, audiobooks), the Request button (or active request status / `Available` mark) sits right in the hero header. For divided titles (series), the hero CTA summarizes the current selection (e.g. `Request Season 2` or `Request 2 seasons`) and scrolls to / submits the season selection.
- **Click-to-Load Trailer Modal:**
  - Clicking `Watch trailer` opens an accessible dialog (`Escape` closes, focus trapped).
  - Before mounting any iframe, displays a clean play gate explaining that playing loads `youtube-nocookie.com` (privacy-preserving per ADR-0038), with `Play trailer` (mounts the `16:9` iframe with `referrerpolicy="strict-origin-when-cross-origin"`) and `Open on YouTube` external link.
- **Series — Interactive Season Switcher & Episode Guide:**
  - Horizontal season pills (`Season 1 · Available`, `Season 2 · 10 episodes`, etc., matching `request_parts()` which excludes season 0).
  - Active season header shows the season's availability/request state and, when requestable, a checkbox to include/exclude that season in the request (plus a `Select all missing` action when multiple seasons are unrequested).
  - Below the header: full **Episode Guide** rows for the selected season — fetched on demand via `GET /api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items` (NOT polled every 15s and NOT bundled into `readRequestableTitle` so Quick-Inspect stays lightweight) — showing monospace episode code (`S02E01`), episode title, air date, runtime, and full episode description (omitted cleanly when empty).
  - If a TMDB-discovered series has no `tvdb_id` yet, the page still renders the TMDB summary, backdrop, and trailer cleanly with a calm status note (`Can't be requested yet`) instead of a 404.
  - On mobile (`< 48rem`), selecting one or more seasons pins a compact sticky bottom action bar (`Request N seasons` + remaining quota) so the user doesn't have to scroll back to the top to submit.
- **Movie — Release Timeline & Collection:**
  - Displays a clean milestone strip for available release dates (`Theatrical`, `Digital`, `Physical`) — omitted when none are known.
  - Displays collection badge (`Collection: Dune`) and studio when present.
- **Audiobook — Credits & Edition Details:**
  - Displays authors, narrators, publisher, abridged/unabridged indicator, runtime, and series/collection position.

## Backend, plugin, and API architecture

### 1. Plugin contract (`packages/plugin-api`)

Add backward-compatible discovery and external-ID bridge capabilities in `solarr_plugin_api/metadata_provider.py` (with full codec & runtime support in `src/solarr/plugins/results.py` and `runtime.py`, documented in `docs/plugins.md`):

```python
class DiscoveryFeed(StrEnum):
    TRENDING = "trending"
    POPULAR = "popular"
    UPCOMING = "upcoming"
    TOP_RATED = "top_rated"


@dataclass(frozen=True, slots=True)
class MetadataDiscoveryQuery:
    kind: MetadataKind
    feed: DiscoveryFeed
    limit: int = 20
    page: int = 1


@dataclass(frozen=True, slots=True)
class MetadataDiscoveryPage:
    candidates: tuple[MetadataCandidate, ...]
    has_more: bool = False


@runtime_checkable
class DiscoveryMetadataProvider(Protocol):
    def browse(self, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage: ...


@dataclass(frozen=True, slots=True)
class MetadataBridgeResult:
    """Alternate identifiers plus optional artwork/trailer overlay from a discovery provider."""

    title: str
    identifiers: tuple[MetadataIdentifier, ...]
    year: int | None = None
    overview: str = ""
    genres: tuple[str, ...] = ()
    runtime_minutes: int | None = None
    rating: float | None = None
    rating_votes: int = 0
    images: tuple[MetadataImage, ...] = ()
    trailer_id: str = ""
    network: str = ""
    status: str = ""


@runtime_checkable
class IdentifierBridgeProvider(Protocol):
    def bridge_identifier(self, request: MetadataLookup) -> MetadataBridgeResult | None: ...
```

Extend `MetadataCandidate` with optional fields (all defaulted so existing providers remain valid):
- `rating: float | None = None`
- `backdrop_url: str = ""`

### 2. Built-in metadata providers (`src/solarr/builtins/`)

- **TMDB (`_tmdb.py`, Movies + Series/Anime discovery & bridge):**
  - Implement `browse()` for **both** `MetadataKind.MOVIE` and `MetadataKind.SERIES` (`include_adult=false` on every call, `page` forwarded, `has_more = page < total_pages`):
    - Movies: `trending/movie/week`, `movie/popular`, `discover/movie?primary_release_date.gte=<tomorrow>&sort_by=popularity.desc` (`UPCOMING`), `movie/top_rated`.
    - Series: `trending/tv/week`, `tv/popular`, `discover/tv?first_air_date.gte=<tomorrow>&sort_by=popularity.desc` (`UPCOMING`), `tv/top_rated`.
    - Populate `rating` (`vote_average`) and bounded `backdrop_url` (`w1280` derived from `image_base_url` instead of `/original`).
  - Implement `bridge_identifier()` for `MetadataKind.SERIES` (`namespace == "tmdb"`) fetching `/tv/{id}?append_to_response=external_ids,videos` and returning `MetadataBridgeResult` (carrying `tvdb` / `imdb` IDs, `w1280` fanart, YouTube `trailer_id`, and summary fields for unbridgeable shows).
  - Manifest adds `"browse:movie"`, `"browse:series"`, `"bridge:series"` (keeping `"series"` out of TMDB's manifest so general library routing is untouched).
- **TVDB (`_tvdb.py`, Series catalog):**
  - Continues owning series episode catalogs, absolute numbering, and Sonarr-compatible IDs. Extend `lookup()` to extract background/fanart artwork (`artworks` type 3 → `MetadataImage("fanart", ...)`) and validated YouTube `trailer_id` from `trailers`, alongside `episodes`.
- **Audible (`_audible.py`, Audiobooks):**
  - Add `rating` to `_SEARCH_GROUPS` and implement `browse()` using `1.0/catalog/products` (`page` / `has_more`) sorted by `BestSellers`, `PubDate`, and `AvgRating` (verified against Audible's catalog response; falling back cleanly if unsupported).

### 3. Shared resolver, Request browsing & artwork (`src/solarr/requests/`)

- **One shared resolver (`resolve_requestable` used by `RequestBrowser` AND `RequestService._resolve`):**
  - Try native `MetadataProviderService.resolve_with_provider(lookup)` first.
  - Only when `UnservedNamespace` is raised, invoke `bridge_identifier(lookup)` via an enabled `bridge:<kind>` provider:
    - If bridged to a native identifier (e.g. `tvdb`), cache the `(source_id -> native_id)` pair in a bounded LRU (so discovery cards can match held TVDB titles and existing TVDB requests), resolve the full `MetadataResult` from the native provider (preserving its `instance_key`), and overlay **only** missing `fanart` and `trailer_id` — **never merging identifiers** (avoiding `namespace_ids()` conflicts).
    - If the bridge succeeds with no native ID (e.g. brand-new TMDB show with no `tvdb_id`), `RequestBrowser.title()` returns a read-only summary (`requestable=False`) while `POST /api/v1/requests` refuses with `not_requestable`; if the bridge call itself fails, raise `SourceUnavailable` (503).
- **`RequestBrowser.browse(user_id, kind, feed, page=1)`:**
  - `kind` may be `"all"` (every allowed & set-up kind) or a specific allowed kind.
  - Queries providers via the requester-isolated 10-minute `AnswerCache`, interleaves across kinds, deduplicates via `once_per_title`, remembers `poster_url` and `backdrop_url` in bounded LRU maps, attaches library `Holding` marks (checking cached bridged IDs too), and attaches rolled-up `request_status`.
  - Returns per-kind states (`items`, `has_more`, `unsupported_kinds`, `unavailable_kinds`) rather than an ambiguous boolean.
- **`RequestBrowser.search(user_id, kind, term)` parity:**
  - Accepts `kind="all"` using the same set-up/allowed filtering, interleaving, `request_status` rollup, and backdrop LRU.
- **`request_status` rollup precedence:**
  - Excludes `removed`. Precedence across active `TitleRequest` rows on a title: `downloading > searching > on_hold > partly_available > not_found_yet > not_out_yet > available`.
  - On poster cards, a title-level `holding.status == "available"` is the **only** thing that displays `Available` (a single available season on a multi-season series never marks the whole series `Available`). In-flight `request_status` (`downloading`, `searching`, `on_hold`) takes visual precedence over `partly_available`.
- **`RequestBrowser.backdrop(user_id, kind, identifier)`:**
  - Mirrors `poster()`, checking the remembered backdrop LRU first and falling back to the shared resolver's `fanart` image URL, served through `ArtworkService` inside the 256 MB requester cache budget.

### 4. Native API (`src/solarr/api/requests.py` & `frontend_cache.py`)

- **`GET /api/v1/requests/discover`** (`operation_id="discoverRequestable"`):
  - Query params: `feed: DiscoveryFeed = TRENDING`, `kind: str = "all"`, `page: int = 1` (`ge=1, le=50`).
  - Returns `DiscoverRequestableResponse(items, has_more, unsupported_kinds, unavailable_kinds)`.
- **`GET /api/v1/requests/search`** (`operation_id="searchRequestable"`):
  - Accepts `kind="all"` in addition to individual allowed kinds, returning `list[RequestCandidateResponse]`.
- **Extend `RequestCandidateResponse`:**
  - Add `rating: float | None`, `has_backdrop: bool`, `request_status: RequestStatus | None`.
- **`GET /api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop`** (`operation_id="readRequestableBackdrop"`):
  - Returns `image/*` with `Cache-Control: private` (registered in `tests/test_native_contract.py`, `tests/test_accounts.py`, and `tests/test_cli_sync.py`).
- **`GET /api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items`** (`operation_id="listRequestablePartItems"`):
  - Returns `list[RequestablePartItemResponse]` (`code`, `number`, `title`, `air_date`, `runtime_minutes`, `overview`), projected through `RequestableModule.request_part_items()`, fetched on demand when a season is selected (not polled).
- **Extend `RequestableTitleResponse`:**
  - Add `requestable: bool`, `has_backdrop: bool`, `trailer_id: str | None`, `certification: str | None`, `status: str | None`, `network: str | None`, `studio: str | None`, `publisher: str | None`, `abridged: bool | None`, `rating_votes: int | None`, `collection_title: str | None`, `theatrical_release: dt.date | None`, `digital_release: dt.date | None`, `physical_release: dt.date | None`.
- **CSP (`src/solarr/api/http/frontend_cache.py`):**
  - Add `frame-src https://www.youtube-nocookie.com` so the click-to-load trailer modal renders in served production builds.

## What is left to the builder

- Exact React component decomposition under `frontend/src/features/requests/`, i18n message keys, and TanStack Query cache keys / prefetching (e.g. prefetching title detail when Quick-Inspect opens).
- Exact swipe-gesture threshold and scroll-snap polyfill/sync logic for the mobile tab underline indicator.
- OpenAPI schema regeneration, TypeScript client regeneration, Python SDK regeneration (`tools/generate_python_sdk.py`), and CLI alignment check per `docs/development.md`.
- Unit, API contract (including requester isolation tests), and browser verification (`solarr-ui-verify` at 320px, 390px, 768px, 1024px, 1440px in light, dark, and high-contrast themes).
