# Requests Discovery Feed and Rich Media Item Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform Solarr's requester experience into a filterable, thumb-friendly discovery feed (powered by TMDB for movies/TV/anime and Audible for audiobooks) with Quick-Inspect drawers/sheets, mobile swipeable feed tabs, and an atmospheric Stage Media Item page with backdrops, click-to-load trailers, episode descriptions, and release timelines.

**Architecture:** Add a backward-compatible `DiscoveryMetadataProvider` protocol to `solarr-plugin-api` using explicit per-kind browse capabilities (`browse:movie`, `browse:series`, `browse:audiobook`) so general library search/lookup routing stays untouched. TMDB powers movie and series discovery and bridges TMDB series IDs to `tvdb_id` via `external_ids` (while preserving TMDB backdrops and YouTube trailers); TVDB adds fanart and trailers to series lookups; Audible adds audiobook discovery. Expose `GET /api/v1/requests/discover`, `kind="all"` search, same-origin `/backdrop`, and media-module-projected part items (episodes) on `/api/v1/requests`, then build the responsive React/TanStack UI on Solarr's existing semantic tokens.

**Tech Stack:** Python 3.12+, FastAPI, Pydantic, `solarr-plugin-api`, pytest, `ty`, `ruff`; TypeScript, React 19, TanStack Router/Query, React Aria Components, Tailwind CSS v4 (semantic tokens only), Lingui i18n, Vitest, Playwright (`tools/ui_verify.py`).

**Spec:** [docs/superpowers/specs/2026-12-30-requests-discovery-and-detail-design.md](../specs/2026-12-30-requests-discovery-and-detail-design.md)

## Global Constraints

- **Same-origin artwork (ADR-0038):** Never return remote image URLs to the browser. All posters and backdrops are served by `/api/v1/requests/titles/{kind}/{namespace}/{value}/poster` and `/backdrop` inside the requester's 256 MB artwork budget.
- **Requester isolation (ADR-0094):** All new endpoints live under `/api/v1/requests`, require `requests.own`, refuse with `403 requests_off` when requests are disabled, use requester-only response models, and never leak library paths, files, profiles, unrequested held titles without files, or other users' requests.
- **Privacy on trailers:** Never mount a YouTube `<iframe>` automatically while browsing; only mount `https://www.youtube-nocookie.com/embed/{trailer_id}` after an explicit user click inside the trailer dialog, with an external YouTube link fallback.
- **No media-type conditionals in core:** Core `src/solarr/requests/` and `src/solarr/api/requests.py` must not branch on `if kind == "series":` / `if is_tv:`. Part items (episodes) come through `RequestableModule`.
- **Dependency direction:** `solarr` → `solarr-plugin-api` / `solarr-parser`; never reverse. `solarr-sdk-python` and `frontend/src/api/generated/` are regenerated, never hand-edited.
- **Design tokens & accessibility (`DESIGN.md`):** Use only Solarr semantic tokens in `frontend/src/design/tokens.css` (light, dark, high-contrast). WCAG 2.2 AA contrast, visible focus, keyboard navigation, and `prefers-reduced-motion` support at 320px, 390px, 768px, 1024px, and 1440px.
- **Strict typing & lint:** All Python passes `uv run ty check` and `uv run ruff check`; all frontend passes typecheck, lint, i18n compile, and Vitest.

## Review Focus

1. **TMDB-discovered series without a `tvdb_id` in `external_ids`:** Opening or requesting a brand-new TMDB show that lacks a `tvdb_id` must not crash with 500 or leak a stack trace — it must either fall back cleanly or return a standard 404/refusal without corrupting library state. *(Tested in Task 4)*
2. **Requests disabled (`requests.enabled = false`) on new routes:** `GET /api/v1/requests/discover` and `GET /api/v1/requests/titles/.../backdrop` must both enforce `403 requests_off` and never be reachable by non-requester roles. *(Tested in Task 5)*
3. **Provider without `DiscoveryMetadataProvider` (or one kind failing while another succeeds):** `GET /api/v1/requests/discover?kind=series` with a search-only provider must return `200 { items: [], discovery_supported: false }` (not `503`), and `kind=all` must still return items from working kinds when one kind fails. *(Tested in Task 4 & Task 5)*
4. **Multi-season `request_status` rollup + `holding` precedence:** A series with Season 1 `available`, Season 2 `downloading`, and Season 3 `removed` must report `request_status = "downloading"` on both discovery and search cards, and display the in-flight badge over `partly_available`. *(Tested in Task 4 & Task 7)*
5. **Trailer modal privacy & keyboard focus trap:** Opening a title page with a `trailer_id` must render zero `<iframe>` elements until the user clicks `Play trailer` inside the modal; pressing `Escape` closes the modal/drawer/sheet and restores focus to the triggering control. *(Tested in Task 7 & Task 9)*

---

## File Structure

- `packages/plugin-api/src/solarr_plugin_api/metadata_provider.py` — `DiscoveryFeed`, `MetadataDiscoveryQuery`, `DiscoveryMetadataProvider` protocol, `MetadataCandidate.rating` / `backdrop_url`.
- `packages/plugin-api/src/solarr_plugin_api/__init__.py` — re-export new discovery types.
- `src/solarr/builtins/_tmdb.py` & `tmdb.py` — TMDB `browse()` for movies & series, `external_ids` + trailer/fanart series bridge, `browse:movie` / `browse:series` / `bridge:series` capabilities.
- `src/solarr/builtins/_tvdb.py` — TVDB `lookup()` fanart (`artworks` type 3) and YouTube `trailer_id`.
- `src/solarr/builtins/_audible.py` & `audible.py` — Audible `browse()` for audiobooks and `browse:audiobook` capability.
- `src/solarr/plugins/metadata.py` — `MetadataProviderService.browse()` and `bridge_series_identifier()`.
- `src/solarr/media/requesting.py`, `src/solarr/media/tv.py`, `src/solarr/media/movie.py`, `src/solarr/media/audiobook.py` — `RequestablePartItem` dataclass and `RequestableModule.request_part_items(metadata, part_key)`.
- `src/solarr/requests/browsing.py` — `RequestBrowser.browse()`, `kind="all"` search, `backdrop()`, `request_status` rollup, TMDB→TVDB series bridge.
- `src/solarr/api/requests.py` — `GET /api/v1/requests/discover`, `GET /api/v1/requests/titles/.../backdrop`, `kind="all"` on search, extended `RequestCandidateResponse` and `RequestableTitleResponse`.
- `src/solarr/openapi.json`, `packages/sdk-python/`, `frontend/src/api/generated/` — regenerated contracts.
- `frontend/src/api/artwork.ts`, `frontend/src/api/reads.ts`, `frontend/src/api/queries.ts`, `frontend/src/routing/state.ts` — backdrop URL builder, discovery/detail read models, TanStack queries, URL search state.
- `frontend/src/features/requests/discovery-card.tsx` — shared 2:3 poster card with quiet status pill, rating, and selection state.
- `frontend/src/features/requests/quick-inspect.tsx` — shared Quick-Inspect content rendered as right-hand drawer (≥ 64rem) or bottom sheet (< 48rem).
- `frontend/src/features/requests/mobile-feed-pager.tsx` — horizontal scroll-snap feed pager with live sliding amber underline indicator and dismissible first-visit swipe hint.
- `frontend/src/features/requests/trailer-modal.tsx` — click-to-load privacy-preserving YouTube trailer dialog.
- `frontend/src/features/requests/my-requests-page.tsx` — redesigned Discovery Feed page (desktop top bar + spotlight + grid + right drawer; mobile header + swipeable pager + thumb-zone bottom dock + filter/inspect sheets).
- `frontend/src/features/requests/request-title-page.tsx` — upgraded Stage Detail page (backdrop stage, trailer trigger, season switcher + episode guide, movie release timeline, mobile sticky season request bar).

---

### Task 1: Plugin API discovery contract (`solarr-plugin-api`)

**Files:**
- Modify: `packages/plugin-api/src/solarr_plugin_api/metadata_provider.py`
- Modify: `packages/plugin-api/src/solarr_plugin_api/__init__.py`
- Test: `tests/test_plugin_api_discovery.py`

**Interfaces:**
- Consumes: existing `MetadataKind`, `MetadataCandidate`, `MetadataProvider` in `solarr_plugin_api.metadata_provider`.
- Produces:
  - `DiscoveryFeed(StrEnum)` with members `TRENDING = "trending"`, `POPULAR = "popular"`, `UPCOMING = "upcoming"`, `TOP_RATED = "top_rated"`
  - `MetadataDiscoveryQuery(kind: MetadataKind, feed: DiscoveryFeed, limit: int = 20)`
  - `DiscoveryMetadataProvider(Protocol)` (`@runtime_checkable`) with `def browse(self, request: MetadataDiscoveryQuery) -> tuple[MetadataCandidate, ...]: ...`
  - `MetadataCandidate` gains defaulted fields `rating: float | None = None`, `backdrop_url: str = ""` (validating `rating >= 0` when not `None`).

- [ ] **Step 1: Write the failing test**

Create `tests/test_plugin_api_discovery.py` asserting:
- `DiscoveryFeed` has all four exact string values (`trending`, `popular`, `upcoming`, `top_rated`).
- `MetadataDiscoveryQuery(MetadataKind.MOVIE, DiscoveryFeed.TRENDING, limit=0)` raises `ValueError`.
- `MetadataCandidate` defaults `rating=None` and `backdrop_url=""`, accepts `rating=8.7` and `backdrop_url="https://example.test/bg.jpg"`, and rejects negative `rating`.
- A class implementing `browse(self, request: MetadataDiscoveryQuery) -> tuple[MetadataCandidate, ...]` satisfies `isinstance(obj, DiscoveryMetadataProvider)`, while a search-only provider does not.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_plugin_api_discovery.py -v`
Expected: FAIL with `ImportError` for `DiscoveryFeed`.

- [ ] **Step 3: Implement discovery types in `metadata_provider.py` and re-export in `__init__.py`**

Add `DiscoveryFeed`, `MetadataDiscoveryQuery`, `DiscoveryMetadataProvider`, and the two defaulted fields on `MetadataCandidate` in `packages/plugin-api/src/solarr_plugin_api/metadata_provider.py`, and export them from `packages/plugin-api/src/solarr_plugin_api/__init__.py`.

- [ ] **Step 4: Run tests and typecheck**

Run: `uv run pytest tests/test_plugin_api_discovery.py -v && uv run ty check packages/plugin-api`
Expected: PASS, 0 type errors.

- [ ] **Step 5: Commit**

```bash
git add packages/plugin-api tests/test_plugin_api_discovery.py
git commit -m "feat(plugin-api): add optional DiscoveryMetadataProvider contract"
```

---

### Task 2: Built-in providers — TMDB (movies + series discovery & bridge), TVDB (fanart + trailer), Audible (discovery)

**Files:**
- Modify: `src/solarr/builtins/_tmdb.py`
- Modify: `src/solarr/builtins/tmdb.py`
- Modify: `src/solarr/builtins/_tvdb.py`
- Modify: `src/solarr/builtins/_audible.py`
- Modify: `src/solarr/builtins/audible.py`
- Test: `tests/test_builtin_discovery_providers.py`

**Interfaces:**
- Consumes: `DiscoveryFeed`, `MetadataDiscoveryQuery`, `DiscoveryMetadataProvider`, `MetadataCandidate`, `MetadataImage` from Task 1.
- Produces:
  - `TmdbMetadataProvider.browse(request: MetadataDiscoveryQuery) -> tuple[MetadataCandidate, ...]` supporting `MOVIE` and `SERIES`; manifest capabilities add `"browse:movie"`, `"browse:series"`, `"bridge:series"`.
  - `TmdbMetadataProvider.resolve_series_bridge(tmdb_id: str) -> MetadataResult | None` returning a `MetadataResult(MetadataKind.SERIES, ...)` carrying `identifiers` (`tmdb`, plus `tvdb` and `imdb` from `external_ids` when present), `images` (`poster`, `fanart`), and `trailer_id` (from `videos`).
  - `TvdbMetadataProvider.lookup()` populates `MetadataImage("fanart", ...)` from `artworks` (type `3`) and `trailer_id` (YouTube video key parsed from `trailers` URLs).
  - `AudibleMetadataProvider.browse(request: MetadataDiscoveryQuery) -> tuple[MetadataCandidate, ...]` supporting `AUDIOBOOK`; manifest capabilities add `"browse:audiobook"`.

- [ ] **Step 1: Write failing tests**

Create `tests/test_builtin_discovery_providers.py` with stubbed HTTP responses testing:
- `TmdbMetadataProvider.browse()` for `MOVIE` (`trending/movie/week`, `movie/popular`, `movie/upcoming`, `movie/top_rated`) and `SERIES` (`trending/tv/week`, `tv/popular`, `tv/on_the_air`, `tv/top_rated`), verifying `rating`, `poster_url`, `backdrop_url`, `year`, and `limit`.
- `TmdbMetadataProvider.resolve_series_bridge("95396")` extracts `tvdb` identifier from `external_ids`, `fanart` image from `backdrop_path`, and YouTube `trailer_id` from `videos`; returns `identifiers` with only `tmdb` when `tvdb_id` is `None`.
- `TvdbMetadataProvider.lookup()` extracts `fanart` from `artworks` with `type == 3` and YouTube video key from `trailers` (e.g. `https://www.youtube.com/watch?v=xEQP4VVuyrY` and `https://youtu.be/xEQP4VVuyrY`).
- `AudibleMetadataProvider.browse()` maps `TRENDING`/`POPULAR` → `BestSellers`, `UPCOMING` → `PubDate`, `TOP_RATED` → `AvgRating`, populating `rating` (scaled to 0–10 matching `lookup()`) and `poster_url`.

- [ ] **Step 2: Run tests to verify failure**

Run: `uv run pytest tests/test_builtin_discovery_providers.py -v`
Expected: FAIL (`AttributeError: browse`).

- [ ] **Step 3: Implement provider methods and manifest capabilities**

Update `_tmdb.py`, `tmdb.py`, `_tvdb.py`, `_audible.py`, and `audible.py` keeping `"series"` OUT of TMDB's manifest so general library series search/lookup routing remains unchanged.

- [ ] **Step 4: Run tests, existing provider tests, and typecheck**

Run: `uv run pytest tests/test_builtin_discovery_providers.py tests/test_tmdb*.py tests/test_tvdb*.py tests/test_audible*.py -v && uv run ty check src/solarr/builtins`
Expected: PASS, 0 type errors.

- [ ] **Step 5: Commit**

```bash
git add src/solarr/builtins tests/test_builtin_discovery_providers.py
git commit -m "feat(builtins): add discovery feeds to TMDB/Audible and fanart/trailers to TVDB"
```

---

### Task 3: Media-module part items interface & `MetadataProviderService` browse/bridge

**Files:**
- Modify: `src/solarr/media/requesting.py`
- Modify: `src/solarr/media/tv.py`
- Modify: `src/solarr/media/movie.py`
- Modify: `src/solarr/media/audiobook.py`
- Modify: `src/solarr/plugins/metadata.py`
- Test: `tests/test_requestable_part_items.py`

**Interfaces:**
- Consumes: `DiscoveryMetadataProvider`, `MetadataDiscoveryQuery` (Task 1); `TmdbMetadataProvider.browse`, `resolve_series_bridge` (Task 2).
- Produces:
  - `RequestablePartItem(code: str, number: int, title: str, air_date: date | None, runtime_minutes: int | None, overview: str)` in `src/solarr/media/requesting.py`.
  - `RequestableModule.request_part_items(self, metadata: MetadataResult, part_key: str) -> tuple[RequestablePartItem, ...]`: TV returns formatted episodes (`S02E01`, etc.) for that season key ordered by episode number; Movie and Audiobook return `()`.
  - `MetadataProviderService.supports_browse(self, kind: MetadataKind) -> bool`
  - `MetadataProviderService.browse(self, request: MetadataDiscoveryQuery, *, answers: AnswerCache | None = None) -> tuple[MetadataCandidate, ...]`
  - `MetadataProviderService.bridge_series(self, identifier: MetadataIdentifier, *, answers: AnswerCache | None = None) -> MetadataResult | None` (calls `resolve_series_bridge` on any enabled provider with `"bridge:series"` capability when `identifier.namespace == "tmdb"`).

- [ ] **Step 1: Write failing tests**

Create `tests/test_requestable_part_items.py` verifying:
- TV module's `request_part_items(metadata, "season:2")` returns `RequestablePartItem` entries with `code="S02E01"`, title, `air_date`, `runtime_minutes`, and `overview`, and excludes episodes from other seasons.
- Movie and Audiobook modules return `()`.
- `MetadataProviderService.supports_browse()` returns `True` only when an enabled provider declares `browse:<kind>`.
- `MetadataProviderService.browse()` caches results in `answers`, deduplicates by identifier, and raises `NoMetadataSource` when no provider declares `browse:<kind>`.

- [ ] **Step 2: Run tests to verify failure**

Run: `uv run pytest tests/test_requestable_part_items.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement `RequestablePartItem`, module methods, and `MetadataProviderService.browse` / `bridge_series`**

Implement in `requesting.py`, `tv.py`, `movie.py`, `audiobook.py`, and `plugins/metadata.py`.

- [ ] **Step 4: Run tests and typecheck**

Run: `uv run pytest tests/test_requestable_part_items.py -v && uv run ty check src/solarr/media src/solarr/plugins`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/solarr/media src/solarr/plugins/metadata.py tests/test_requestable_part_items.py
git commit -m "feat(media,plugins): project part items via RequestableModule and add provider browse/bridge"
```

---

### Task 4: `RequestBrowser` discovery, `kind="all"` search, backdrop proxy, status rollup, and TMDB→TVDB bridge

**Files:**
- Modify: `src/solarr/requests/browsing.py`
- Modify: `src/solarr/library/artwork.py` (add `fanart_url_of(metadata: MetadataResult) -> str` alongside `poster_url_of`)
- Test: `tests/test_request_browsing_discovery.py`

**Interfaces:**
- Consumes: `MetadataProviderService.browse`, `supports_browse`, `bridge_series`, `RequestableModule.request_part_items` (Task 3).
- Produces:
  - `FoundTitle` gains `request_status: RequestStatus | None = None`.
  - `BrowsedFeed(items: tuple[FoundTitle, ...], discovery_supported: bool)`.
  - `RequestableTitle` gains `part_items: Mapping[str, tuple[RequestablePartItem, ...]]` and `has_backdrop: bool` (plus merged `trailer_id` / `fanart` when bridged from TMDB).
  - `RequestBrowser.browse(user_id: int, kind: str, feed: DiscoveryFeed) -> BrowsedFeed`
  - `RequestBrowser.search(user_id: int, kind: str, term: str) -> tuple[FoundTitle, ...]` (now accepts `kind="all"`, populates backdrop LRU, and computes `request_status`).
  - `RequestBrowser.backdrop(user_id: int, kind: str, identifier: MetadataIdentifier) -> Artwork`

- [ ] **Step 1: Write failing tests (including Review Focus items #1, #3, #4)**

Create `tests/test_request_browsing_discovery.py` covering:
- `browse(user_id, "all", TRENDING)` queries every allowed & set-up kind (`Remaining.set_up`), round-robin interleaves results, attaches `holding` and rolled-up `request_status`, and remembers poster + backdrop URLs.
- **Review Focus #3:** When a queried kind has no discovery-capable provider, `browse()` returns `BrowsedFeed(items=(), discovery_supported=False)` (not `SourceUnavailable`). When `kind="all"` has one failing kind and one succeeding kind, returns the succeeding items without raising.
- **Review Focus #4:** Multi-season `request_status` rollup excludes `removed` and follows strict precedence `downloading > queued > searching > not_found_yet > not_out_yet > available` on both `browse()` and `search()`.
- **Review Focus #1:** Opening a TMDB-discovered series (`kind="series", namespace="tmdb", value="95396"`) bridges to `tvdb_id` via `bridge_series()`, resolves full episodes via TVDB, and preserves TMDB's `fanart` and `trailer_id` when TVDB lacks them; if `bridge_series()` has no `tvdb_id`, falls back cleanly to `LookupError` (404) without raising 500.
- `backdrop()` serves cached same-origin artwork from the remembered backdrop LRU or `_described()` fanart, and raises `LookupError` when none exists.

- [ ] **Step 2: Run tests to verify failure**

Run: `uv run pytest tests/test_request_browsing_discovery.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement `fanart_url_of` and `RequestBrowser` extensions**

Implement in `src/solarr/library/artwork.py` and `src/solarr/requests/browsing.py` using requester-isolated caches and bounded `BACKDROPS_HELD = 2048` LRU.

- [ ] **Step 4: Run tests and typecheck**

Run: `uv run pytest tests/test_request_browsing_discovery.py tests/test_requests*.py -v && uv run ty check src/solarr/requests src/solarr/library`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/solarr/library/artwork.py src/solarr/requests/browsing.py tests/test_request_browsing_discovery.py
git commit -m "feat(requests): add discovery browsing, all-kind search, backdrops, and TMDB series bridge"
```

---

### Task 5: Native API routes, contract tests, and OpenAPI / SDK / Frontend client regeneration

**Files:**
- Modify: `src/solarr/api/requests.py`
- Modify: `tests/test_native_contract.py` (register `readRequestableBackdrop` alongside `readRequestablePoster`)
- Regenerate: `src/solarr/openapi.json`, `packages/sdk-python/`, `frontend/src/api/generated/`
- Test: `tests/test_requests_discovery_api.py`

**Interfaces:**
- Consumes: `RequestBrowser.browse`, `backdrop`, extended `FoundTitle` and `RequestableTitle` (Task 4).
- Produces:
  - `GET /api/v1/requests/discover` (`operation_id="discoverRequestable"`) → `DiscoverRequestableResponse(items, discovery_supported)`
  - `GET /api/v1/requests/search` (`operation_id="searchRequestable"`) accepting `kind="all"`
  - `GET /api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop` (`operation_id="readRequestableBackdrop"`) → `image/*`
  - Extended `RequestCandidateResponse` (`rating`, `has_backdrop`, `request_status`)
  - Extended `RequestablePartResponse` (`items: list[RequestablePartItemResponse]`)
  - Extended `RequestableTitleResponse` (`has_backdrop`, `trailer_id`, `certification`, `status`, `network`, `studio`, `publisher`, `abridged`, `rating_votes`, `collection_title`, `theatrical_release`, `digital_release`, `physical_release`).

- [ ] **Step 1: Write failing API & isolation tests (Review Focus #2 & #3)**

Create `tests/test_requests_discovery_api.py` verifying:
- Requester (`requests.own`) can call `GET /api/v1/requests/discover`, `GET /api/v1/requests/search?kind=all&term=...`, `GET /api/v1/requests/titles/.../backdrop`, and receives enriched `RequestableTitleResponse` with `parts[].items`, `trailer_id`, `has_backdrop`, and release dates.
- **Review Focus #2:** When `requests.enabled = false`, `discover` and `backdrop` return `403` with `code="requests_off"`. Admin and API key principals cannot access requester-only routes.
- No remote image URL (`http://` or `https://`) appears anywhere in `discover`, `search`, or `readRequestableTitle` JSON responses.

- [ ] **Step 2: Run tests to verify failure**

Run: `uv run pytest tests/test_requests_discovery_api.py -v`
Expected: FAIL (404 on `/discover` and `/backdrop`).

- [ ] **Step 3: Implement API routes and models in `src/solarr/api/requests.py` and register backdrop in `tests/test_native_contract.py`**

Wire routes using `_RequestsRoute` so the `requests_off` guard applies automatically.

- [ ] **Step 4: Regenerate OpenAPI, Python SDK, and TypeScript client, and run backend verification**

Run:
```bash
uv run python tools/export_openapi.py
uv run python tools/generate_python_sdk.py
cd frontend && npm run generate:api && cd ..
uv run pytest tests/test_requests_discovery_api.py tests/test_native_contract.py tests/test_requests*.py -v
uv run ty check && uv run ruff check
```
Expected: All pass with 0 errors. (Check `docs/development.md#keep-the-cli-in-step-with-the-api` — requester routes are browser-session-only `requests.own`, not CLI admin commands.)

- [ ] **Step 5: Commit**

```bash
git add src/solarr/api/requests.py src/solarr/openapi.json packages/sdk-python frontend/src/api/generated tests/test_native_contract.py tests/test_requests_discovery_api.py
git commit -m "feat(api): expose request discovery, backdrops, and rich title details"
```

---

### Task 6: Frontend API adapters, TanStack queries, URL search state, and i18n keys

**Files:**
- Modify: `frontend/src/api/artwork.ts`
- Modify: `frontend/src/api/reads.ts`
- Modify: `frontend/src/api/queries.ts`
- Modify: `frontend/src/routing/state.ts`
- Modify: `frontend/src/routes/requests.index.tsx`
- Modify: `frontend/src/i18n/catalog.ts` (and compile catalogs)
- Test: `frontend/src/api/requests-discovery.test.ts`

**Interfaces:**
- Consumes: generated SDK operations `discoverRequestable`, `searchRequestable`, `readRequestableTitle` (Task 5).
- Produces:
  - `requestableBackdropUrl(kind: string, namespace: string, value: string): string` in `artwork.ts`.
  - `DiscoveryFeed = 'trending' | 'popular' | 'upcoming' | 'top_rated'` and `DiscoverResult`, `RequestablePartItem`, enriched `RequestCandidate` & `RequestableTitle` in `reads.ts`.
  - `discoverRequestableQuery(kind: string, feed: DiscoveryFeed)` in `queries.ts`.
  - `RequestsSearch` extended with `feed?: DiscoveryFeed`, `hideAvailable?: boolean` in `routing/state.ts` and validated in `routes/requests.index.tsx`.

- [ ] **Step 1: Write failing tests**

Create `frontend/src/api/requests-discovery.test.ts` verifying `requestableBackdropUrl` builds the same-origin path with proper encoding, `discoverRequestableQuery` maps snake_case API fields cleanly to camelCase read models, and `RequestsSearch` parser normalizes invalid `feed` values back to `'trending'`.

- [ ] **Step 2: Run test to verify failure**

Run: `cd frontend && npx vitest run src/api/requests-discovery.test.ts`
Expected: FAIL.

- [ ] **Step 3: Implement frontend adapters, queries, URL schema, and i18n entries**

Update `artwork.ts`, `reads.ts`, `queries.ts`, `routing/state.ts`, `routes/requests.index.tsx`, and `i18n/catalog.ts`.

- [ ] **Step 4: Run tests and i18n compile**

Run: `cd frontend && npm run i18n:compile && npx vitest run src/api/requests-discovery.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/api frontend/src/routing/state.ts frontend/src/routes/requests.index.tsx frontend/src/i18n
git commit -m "feat(frontend): add request discovery queries, backdrop URLs, and URL state"
```

---

### Task 7: Shared discovery card, Quick-Inspect drawer/sheet, and click-to-load trailer modal

**Files:**
- Create: `frontend/src/features/requests/discovery-card.tsx`
- Create: `frontend/src/features/requests/quick-inspect.tsx`
- Create: `frontend/src/features/requests/trailer-modal.tsx`
- Test: `frontend/src/features/requests/quick-inspect.test.tsx`

**Interfaces:**
- Consumes: `RequestCandidate`, `RequestableTitle`, `requestablePosterUrl`, `requestableBackdropUrl`, `requestableTitleQuery`, `useRequestTitle` (Task 6).
- Produces:
  - `DiscoveryCard({ candidate, isSelected, onSelect })` — 2:3 poster card using Solarr semantic tokens, showing quiet top-left status pill only when `requestStatus` or `holding` is present (in-flight `requestStatus` takes precedence over `partly_available`), 2-line clamped title, and `year · kind` + `rating ★` footer.
  - `QuickInspect({ candidate, mode: 'drawer' | 'sheet', onClose, onWatchTrailer, from })` — hydrates `requestableTitleQuery` on demand, renders backdrop scrim + trailer button, status badge, overview, genres, 1-click Request (whole titles) or `Choose seasons` / `Request missing seasons`, and `Full page & episode guide` link; `Escape` closes and restores focus.
  - `TrailerModal({ isOpen, title, trailerId, onClose })` — accessible modal with privacy play gate (`Play trailer` mounts `https://www.youtube-nocookie.com/embed/${trailerId}`, plus `Open on YouTube` link).

- [ ] **Step 1: Write failing tests (including Review Focus #4 & #5)**

Create `frontend/src/features/requests/quick-inspect.test.tsx` verifying:
- **Review Focus #4:** `DiscoveryCard` renders `Downloading` when `holding.status === 'partly_available'` and `requestStatus === 'downloading'`, renders `Available` when `holding.status === 'available'`, and renders no corner pill when both are null.
- **Review Focus #5:** `TrailerModal` renders **zero `<iframe>` elements** on open, mounts `youtube-nocookie.com/embed/<id>` only after clicking `Play trailer`, and closes on `Escape`.
- `QuickInspect` hydrates title details on open, submits 1-click request for a whole title, and links to `/requests/$kind/$namespace/$value` with `from` state.

- [ ] **Step 2: Run tests to verify failure**

Run: `cd frontend && npx vitest run src/features/requests/quick-inspect.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `discovery-card.tsx`, `quick-inspect.tsx`, and `trailer-modal.tsx`**

Use Solarr's owned UI primitives (`Button`, `Badge`, `Poster`, `Modal`/React Aria `Dialog`) and `tokens.css` variables exclusively.

- [ ] **Step 4: Run tests**

Run: `cd frontend && npx vitest run src/features/requests/quick-inspect.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/features/requests/discovery-card.tsx frontend/src/features/requests/quick-inspect.tsx frontend/src/features/requests/trailer-modal.tsx frontend/src/features/requests/quick-inspect.test.tsx
git commit -m "feat(frontend): add discovery card, quick-inspect drawer/sheet, and click-to-load trailer modal"
```

---

### Task 8: Redesigned Discovery Feed page (Desktop editorial grid + Mobile swipeable tabs & thumb-zone dock)

**Files:**
- Create: `frontend/src/features/requests/mobile-feed-pager.tsx`
- Modify: `frontend/src/features/requests/my-requests-page.tsx`
- Modify: `frontend/src/features/requests/my-requests-page.test.tsx`

**Interfaces:**
- Consumes: `discoverRequestableQuery`, `searchRequestableQuery`, `myRequestsQuery`, `remainingRequestsQuery` (Task 6); `DiscoveryCard`, `QuickInspect`, `TrailerModal` (Task 7).
- Produces:
  - `MobileFeedPager({ feeds, activeFeed, onChangeFeed, renderPane })` — horizontal `scroll-snap-type: x mandatory` pager with live sliding amber underline indicator synced to scroll ratio, tap-to-switch tab buttons, dismissible first-visit swipe hint (persisted in `localStorage`), and instant snap under `prefers-reduced-motion`.
  - Updated `MyRequestsPage`:
    - Desktop (≥ 48rem): single top bar (search + kind segmented control + `My requests · N` toggleable panel), restrained Spotlight rendered directly from discovery candidates (hidden while searching), single filter row (`Trending`, `Popular`, `Coming soon`, `Top rated` + `Hide available` + quota), responsive poster grid, and right-hand Quick-Inspect drawer (≥ 64rem).
    - Mobile (< 48rem): compact header (`Discover` + quota + `My requests · N`), `MobileFeedPager` over 2-column poster grid, sticky thumb-zone bottom dock (Search + `Filters` button with active count badge), Filter bottom sheet, and Quick-Inspect bottom sheet.
    - Graceful fallback when `discovery_supported === false`: shows calm search-prompt empty state instead of an error.

- [ ] **Step 1: Write failing tests**

Update `frontend/src/features/requests/my-requests-page.test.tsx` to cover:
- Initial load displays Trending discovery grid, restrained Spotlight, `Hide available` filtering, media-kind switching, and collapsible `My requests` panel.
- Searching hides Spotlight, calls `searchRequestableQuery(activeKind, term)`, and renders matching poster cards with `Back to discovery`.
- Clicking a card opens Quick-Inspect; pressing `Escape` closes it.
- When `discovery_supported === false`, renders calm search-only message without an error banner.
- Mobile pager switches active feed on tab click and dismisses the first-visit swipe hint after interaction.

- [ ] **Step 2: Run tests to verify failure**

Run: `cd frontend && npx vitest run src/features/requests/my-requests-page.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `mobile-feed-pager.tsx` and update `my-requests-page.tsx`**

Implement responsive desktop + mobile layouts strictly using Solarr semantic tokens and `useMediaQuery`.

- [ ] **Step 4: Run tests**

Run: `cd frontend && npx vitest run src/features/requests/my-requests-page.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/features/requests/mobile-feed-pager.tsx frontend/src/features/requests/my-requests-page.tsx frontend/src/features/requests/my-requests-page.test.tsx
git commit -m "feat(frontend): redesign requests page with discovery feed, quick-inspect, and mobile swipe tabs"
```

---

### Task 9: Upgraded Stage Media Item Page (Backdrop stage, Episode Guide, Release Timeline, Mobile Sticky CTA) & Final Verification

**Files:**
- Modify: `frontend/src/features/requests/request-title-page.tsx`
- Modify: `frontend/src/features/requests/request-title-page.test.tsx`
- Create: `docs/changelog/requests-discovery-and-detail.md` (user-facing changelog fragment per `AGENTS.md`)

**Interfaces:**
- Consumes: enriched `RequestableTitle` (`hasBackdrop`, `trailerId`, `certification`, `status`, `network`, `studio`, `publisher`, `abridged`, `ratingVotes`, `collectionTitle`, `theatricalRelease`, `digitalRelease`, `physicalRelease`, `parts[].items`), `requestableBackdropUrl` (Task 6), `TrailerModal` (Task 7).
- Produces: upgraded `RequestTitlePage` with:
  - Atmospheric backdrop stage header fading into `--solarr-surface-raised` (with accent-surface fallback when `hasBackdrop === false`), overlapping poster, `h1` title + year, facts row, genre/collection chips, holding badge, overview, primary Request CTA in hero, and `Watch trailer` trigger (opening `TrailerModal`).
  - Divided titles (`parts !== null`): horizontal Season switcher pills with status badges, season header checkbox + `Select all missing` helper, full Episode Guide rows (`S02E01`, title, air date, runtime, full overview), and mobile sticky bottom Request bar when seasons are selected.
  - Whole titles with release dates: Theatrical → Digital → Physical milestone strip (only populated milestones shown).
  - Audiobook edition facts (authors, narrators, publisher, abridged badge).

- [ ] **Step 1: Write failing tests (including Review Focus #5)**

Update `frontend/src/features/requests/request-title-page.test.tsx` to cover:
- Backdrop image renders same-origin `/backdrop` URL when `hasBackdrop` is true, and omits `<img>` when false.
- **Review Focus #5:** `Watch trailer` button appears only when `trailerId` is present; zero `<iframe>` elements exist before clicking `Watch trailer` → `Play trailer`.
- Series page renders Season switcher pills, switches seasons, displays episode code, title, air date, runtime, and episode overview, and submits selected seasons.
- Movie page renders Theatrical / Digital / Physical release timeline and collection badge when present, and submits whole-title request from hero CTA.

- [ ] **Step 2: Run tests to verify failure**

Run: `cd frontend && npx vitest run src/features/requests/request-title-page.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement upgraded `request-title-page.tsx` and add changelog fragment**

Update `frontend/src/features/requests/request-title-page.tsx` (branching on data presence — `parts !== null`, `items.length > 0`, release dates — never hardcoded media-kind switches) and add `docs/changelog/requests-discovery-and-detail.md`.

- [ ] **Step 4: Run full frontend & backend checks + browser verification (`solarr-ui-verify`)**

Run:
```bash
uv run pytest
uv run ty check && uv run ruff check
cd frontend && npm run i18n:compile && npx vitest run && cd ..
```
And run `tools/ui_verify.py` (per `.agents/skills/solarr-ui-verify/SKILL.md`) verifying `/requests` and `/requests/$kind/$namespace/$value` across 390px and 1440px in light, dark, and high-contrast themes (zero horizontal overflow, keyboard focus, axe accessibility).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/features/requests/request-title-page.tsx frontend/src/features/requests/request-title-page.test.tsx docs/changelog/requests-discovery-and-detail.md
git commit -m "feat(frontend): upgrade request title page with backdrop stage, episode guide, and trailers"
```
