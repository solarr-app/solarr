# Requests Discovery Feed and Rich Media Item Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform Solarr's requester experience into a filterable, paged, thumb-friendly discovery feed (powered by TMDB for movies/TV/anime and Audible for audiobooks) with Quick-Inspect drawers/sheets, mobile swipeable feed tabs, and an atmospheric Stage Media Item page with bounded same-origin backdrops, click-to-load trailers, on-demand episode guides, and release timelines.

**Architecture:** Add backward-compatible `DiscoveryMetadataProvider` (paged) and `IdentifierBridgeProvider` protocols to `solarr-plugin-api`, register their codecs across the plugin process boundary (`plugins/results.py` & `plugins/runtime.py`), and use explicit per-kind capabilities (`browse:movie`, `browse:series`, `browse:audiobook`, `bridge:series`) so general library routing is untouched. One shared resolver powers `RequestBrowser` (title/backdrop) AND `RequestService._resolve` (`POST /api/v1/requests`), bridging unknown namespaces to native IDs while overlaying only fanart/trailer (never merging identifiers). Expose `/api/v1/requests/discover`, `kind="all"` search, `/backdrop`, and on-demand `/parts/{part_key}/items`, allow `frame-src https://www.youtube-nocookie.com` in CSP, and build the responsive React/TanStack UI with an owned `BottomSheet` primitive.

**Tech Stack:** Python 3.12+, FastAPI, Pydantic, `solarr-plugin-api`, pytest, `ty`, `ruff`; TypeScript, React 19, TanStack Router/Query, React Aria Components, Tailwind CSS v4 (semantic tokens only), Lingui i18n, Vitest, Playwright (`tools/ui_verify.py`).

**Spec:** [docs/superpowers/specs/2026-12-30-requests-discovery-and-detail-design.md](../specs/2026-12-30-requests-discovery-and-detail-design.md)

## Global Constraints

- **Same-origin bounded artwork (ADR-0038, amended):** Never return remote image URLs to the browser. All posters and backdrops are served by `/api/v1/requests/titles/{kind}/{namespace}/{value}/poster` and `/backdrop` inside the 256 MB requester budget. TMDB backdrops use `w1280` (not `/original`) so they stay under 5 MiB and do not evict posters.
- **Privacy & CSP on trailers:** `content_security_policy()` in `src/solarr/api/http/frontend_cache.py` adds only `frame-src https://www.youtube-nocookie.com`. `trailer_id` is strictly validated as `^[A-Za-z0-9_-]{11}$`. Zero iframes mount until the user clicks `Play trailer`.
- **Requester isolation (ADR-0094, amended):** All new routes live under `/api/v1/requests`, require `requests.own`, refuse with `403 requests_off` when disabled, use requester-only response models, and share the requester-isolated 10-minute `AnswerCache` and 256 MB artwork budget.
- **Never merge identifiers across providers:** When bridging a TMDB-discovered series to TVDB, resolve via the TVDB ID, keep the series provider's `instance_key`, and overlay ONLY missing `fanart` and `trailer_id`.
- **No media-type conditionals in core:** Part items (episodes) come through `RequestableModule.request_part_items()`.
- **Design tokens & accessibility (`DESIGN.md`, amended):** Semantic tokens only (light, dark, high-contrast). WCAG 2.2 AA, keyboard reachability, `prefers-reduced-motion`, validated at all five breakpoints (320, 390, 768, 1024, 1440).

## Review Focus

1. **End-to-end TMDB-discovered series request & deduplication (C1):** Discovering a series via TMDB → opening it → `POST /api/v1/requests` with its TMDB ID → requesting it again via its TVDB search result must create ONE library title and charge ONE weekly quota unit (never `409 not_requestable` and never duplicate titles). *(Tested in Task 4 & Task 5)*
2. **Real-process plugin boundary for `browse` & `bridge_identifier` (C2):** Calling `browse` and `bridge_identifier` across the real plugin subprocess/codec layer (`plugins/results.py` + `plugins/runtime.py`) must round-trip cleanly without `unsupported plugin call`. *(Tested in Task 3)*
3. **Production CSP allows `youtube-nocookie.com` iframe & rejects invalid `trailer_id` (C3):** `content_security_policy()` includes `frame-src https://www.youtube-nocookie.com`, invalid `trailer_id` strings are dropped server-side, and zero `<iframe>` elements exist in the DOM until `Play trailer` is clicked. *(Tested in Task 5, Task 7, Task 9)*
4. **Multi-season `request_status` rollup & holding precedence (C4):** Active rollup excludes `removed` and follows `downloading > searching > on_hold > partly_available > not_found_yet > not_out_yet > available`. A single available requested season never marks the whole series card `Available`; only a title-level `holding.status == "available"` does. *(Tested in Task 4 & Task 7)*
5. **Missing `tvdb_id` & unsupported/failing providers (I2, I8):** A TMDB-discovered series with no `tvdb_id` renders read-only (`requestable=False`, "Can't be requested yet") instead of 404; a failed bridge call returns 503; a provider without `browse` populates `unsupported_kinds` (200, not 503). *(Tested in Task 4, Task 5, Task 8, Task 9)*

---

## File Structure

- `packages/plugin-api/src/solarr_plugin_api/metadata_provider.py` & `__init__.py` — `DiscoveryFeed`, `MetadataDiscoveryQuery` (with `page`), `MetadataDiscoveryPage`, `DiscoveryMetadataProvider`, `MetadataBridgeResult`, `IdentifierBridgeProvider`, `MetadataCandidate(rating, backdrop_url)`.
- `src/solarr/plugins/results.py`, `runtime.py`, `metadata.py` — subprocess codecs, runtime fallbacks, `MetadataProviderService.browse()`, `supports_browse()`, `bridge_identifier()`.
- `src/solarr/builtins/_tmdb.py`, `tmdb.py`, `_tvdb.py`, `_audible.py`, `audible.py` — TMDB movie/series `browse()` (future-dated upcoming, `include_adult=false`, `w1280` backdrops) & `bridge_identifier()`, TVDB fanart + validated YouTube `trailer_id`, Audible `rating` + `browse()`.
- `src/solarr/media/requesting.py`, `tv.py`, `movie.py`, `audiobook.py` — `RequestablePartItem` and `RequestableModule.request_part_items(metadata, part_key)`.
- `src/solarr/requests/browsing.py`, `service.py`, `src/solarr/library/artwork.py` — shared `resolve_requestable` (used by both `RequestBrowser` and `RequestService._resolve`), bridged-ID cache, `browse()`, `kind="all"` search, `backdrop()`, `part_items()`, `request_status` rollup.
- `src/solarr/api/requests.py`, `src/solarr/api/http/frontend_cache.py` — `/discover`, `kind="all"` search, `/backdrop`, `/parts/{part_key}/items`, extended responses, `frame-src https://www.youtube-nocookie.com` CSP.
- `docs/adr/0038-host-owned-artwork.md`, `docs/adr/0094-requester-role.md`, `DESIGN.md`, `docs/plugins.md`, `docs/changelog/requests-discovery-and-detail.md` — governance amendments & changelog fragment.
- `frontend/src/ui/bottom-sheet.tsx` & `index.ts` — owned accessible `BottomSheet` primitive for mobile/tablet Quick-Inspect and Filter sheets.
- `frontend/src/api/artwork.ts`, `reads.ts`, `queries.ts`, `routing/state.ts`, `routes/requests.index.tsx`, `i18n/catalog.ts` — frontend API/query/routing adapters.
- `frontend/src/features/requests/discovery-card.tsx`, `quick-inspect.tsx`, `trailer-modal.tsx`, `mobile-feed-pager.tsx`, `my-requests-page.tsx`, `request-title-page.tsx` — Discovery Feed, Quick-Inspect, Trailer Modal, and Stage Detail Page.

---

### Task 1: Plugin API discovery & identifier-bridge contracts (`solarr-plugin-api`)

**Files:**
- Modify: `packages/plugin-api/src/solarr_plugin_api/metadata_provider.py`
- Modify: `packages/plugin-api/src/solarr_plugin_api/__init__.py`
- Test: `tests/test_plugin_api_discovery.py`

**Interfaces:**
- Consumes: existing `MetadataKind`, `MetadataIdentifier`, `MetadataImage`, `MetadataLookup`, `MetadataCandidate` in `solarr_plugin_api.metadata_provider`.
- Produces:
  - `DiscoveryFeed(StrEnum)`: `TRENDING = "trending"`, `POPULAR = "popular"`, `UPCOMING = "upcoming"`, `TOP_RATED = "top_rated"`
  - `MetadataDiscoveryQuery(kind: MetadataKind, feed: DiscoveryFeed, limit: int = 20, page: int = 1)` (validating `limit >= 1`, `page >= 1`)
  - `MetadataDiscoveryPage(candidates: tuple[MetadataCandidate, ...], has_more: bool = False)`
  - `DiscoveryMetadataProvider(Protocol)` (`@runtime_checkable`): `def browse(self, request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage: ...`
  - `MetadataBridgeResult(title: str, identifiers: tuple[MetadataIdentifier, ...], year: int | None = None, overview: str = "", genres: tuple[str, ...] = (), runtime_minutes: int | None = None, rating: float | None = None, rating_votes: int = 0, images: tuple[MetadataImage, ...] = (), trailer_id: str = "", network: str = "", status: str = "")`
  - `IdentifierBridgeProvider(Protocol)` (`@runtime_checkable`): `def bridge_identifier(self, request: MetadataLookup) -> MetadataBridgeResult | None: ...`
  - `MetadataCandidate` gains defaulted `rating: float | None = None`, `backdrop_url: str = ""` (validating `rating >= 0` when not `None`).

- [ ] **Step 1: Write failing tests** in `tests/test_plugin_api_discovery.py` covering `DiscoveryFeed`, `MetadataDiscoveryQuery` (`limit < 1`, `page < 1`), `MetadataDiscoveryPage`, `MetadataCandidate` defaults/validation, `DiscoveryMetadataProvider`, `MetadataBridgeResult`, and `IdentifierBridgeProvider`.
- [ ] **Step 2: Run test to verify failure:** `uv run pytest tests/test_plugin_api_discovery.py -v`
- [ ] **Step 3: Implement types in `metadata_provider.py` and re-export in `__init__.py`.**
- [ ] **Step 4: Verify:** `uv run pytest tests/test_plugin_api_discovery.py -v && uv run ty check packages/plugin-api && uv run ruff check packages/plugin-api tests/test_plugin_api_discovery.py`
- [ ] **Step 5: Commit:** `git add packages/plugin-api tests/test_plugin_api_discovery.py && git commit -m "feat(plugin-api): add paged discovery and identifier-bridge protocols"`

---

### Task 2: Built-in providers — TMDB (movie + series browse & bridge, `w1280` backdrops), TVDB (fanart + trailer + compat tests), Audible (rating + browse)

**Files:**
- Modify: `src/solarr/builtins/_tmdb.py` & `src/solarr/builtins/tmdb.py`
- Modify: `src/solarr/builtins/_tvdb.py`
- Modify: `src/solarr/builtins/_audible.py` & `src/solarr/builtins/audible.py`
- Test: `tests/test_builtin_discovery_providers.py`

**Interfaces:**
- Consumes: Task 1 protocols & dataclasses.
- Produces:
  - `TmdbMetadataProvider.browse(request: MetadataDiscoveryQuery) -> MetadataDiscoveryPage` for `MOVIE` (`trending/movie/week`, `movie/popular`, `discover/movie?primary_release_date.gte=<tomorrow>&sort_by=popularity.desc&include_adult=false`, `movie/top_rated`) and `SERIES` (`trending/tv/week`, `tv/popular`, `discover/tv?first_air_date.gte=<tomorrow>&sort_by=popularity.desc&include_adult=false`, `tv/top_rated`). Every call passes `include_adult=false` and `page`, sets `has_more = page < total_pages`, and formats backdrop URLs with `w1280` (replacing `/original` in `_image_base_url` when present).
  - `TmdbMetadataProvider.bridge_identifier(request: MetadataLookup) -> MetadataBridgeResult | None` for `SERIES` + `tmdb` using `tv/{id}?append_to_response=external_ids,videos`, returning `tmdb` + `tvdb`/`imdb` IDs, `w1280` fanart, validated 11-char YouTube `trailer_id`, and summary fields.
  - `tmdb.py` manifest capabilities add `"browse:movie"`, `"browse:series"`, `"bridge:series"` (without adding `"series"`).
  - `TvdbMetadataProvider.lookup()` extracts `MetadataImage("fanart", ...)` from `artworks` (`type == 3`) and validated 11-char YouTube `trailer_id` from `trailers`; verify existing compat metadata serialization stays green.
  - `AudibleMetadataProvider`: adds `rating` to `_SEARCH_GROUPS`, implements `browse()` with `page` / `has_more` (`BestSellers`, `PubDate`, `AvgRating`), and adds `"browse:audiobook"` to `audible.py`.

- [ ] **Step 1: Write failing tests** in `tests/test_builtin_discovery_providers.py` covering TMDB movie & series `browse()` (all 4 feeds, `page`, `has_more`, `include_adult=false`, `w1280` backdrop URL), TMDB `bridge_identifier()` (with and without `tvdb_id`, invalid trailer key rejected), TVDB `lookup()` fanart + YouTube trailer extraction + compat metadata projection check, and Audible `browse()` + rating extraction.
- [ ] **Step 2: Run test to verify failure:** `uv run pytest tests/test_builtin_discovery_providers.py -v`
- [ ] **Step 3: Implement provider changes** in `_tmdb.py`, `tmdb.py`, `_tvdb.py`, `_audible.py`, `audible.py`.
- [ ] **Step 4: Verify:** `uv run pytest tests/test_builtin_discovery_providers.py tests/test_metadata_providers.py tests/test_compat*.py -v && uv run ty check src/solarr/builtins && uv run ruff check src/solarr/builtins tests/test_builtin_discovery_providers.py`
- [ ] **Step 5: Commit:** `git add src/solarr/builtins tests/test_builtin_discovery_providers.py && git commit -m "feat(builtins): add discovery feeds, TMDB series bridge, and TVDB fanart/trailers"`

---

### Task 3: Plugin process codecs, `MetadataProviderService` browse/bridge, and `RequestableModule.request_part_items`

**Files:**
- Modify: `src/solarr/plugins/results.py`
- Modify: `src/solarr/plugins/runtime.py`
- Modify: `src/solarr/plugins/metadata.py`
- Modify: `src/solarr/media/requesting.py`, `src/solarr/media/tv.py`, `src/solarr/media/movie.py`, `src/solarr/media/audiobook.py`
- Modify: `tests/request_host.py`, `tests/test_requestable_modules.py` (update test fakes for new `RequestableModule` method)
- Test: `tests/test_requestable_part_items.py`

**Interfaces:**
- Consumes: Task 1 & Task 2 protocols and provider methods.
- Produces:
  - Subprocess codecs + runtime dispatch for `browse` (`MetadataDiscoveryQuery` → `MetadataDiscoveryPage`) and `bridge_identifier` (`MetadataLookup` → `MetadataBridgeResult | None`) in `plugins/results.py` and `plugins/runtime.py` (Review Focus #2).
  - `MetadataProviderService.supports_browse(kind: MetadataKind) -> bool`
  - `MetadataProviderService.browse(request: MetadataDiscoveryQuery, *, answers: AnswerCache | None = None) -> MetadataDiscoveryPage`
  - `MetadataProviderService.bridge_identifier(request: MetadataLookup, *, answers: AnswerCache | None = None) -> MetadataBridgeResult | None`
  - `RequestablePartItem(code: str, number: int, title: str, air_date: date | None, runtime_minutes: int | None, overview: str)` in `src/solarr/media/requesting.py`, and `RequestableModule.request_part_items(metadata: MetadataResult, part_key: str) -> tuple[RequestablePartItem, ...]`.

- [ ] **Step 1: Write failing tests** in `tests/test_requestable_part_items.py` covering TV/Movie/Audiobook `request_part_items`, `MetadataProviderService.browse` / `supports_browse` / `bridge_identifier`, and a **real-process plugin round-trip test** (Review Focus #2) for both `browse` and `bridge_identifier`.
- [ ] **Step 2: Run test to verify failure:** `uv run pytest tests/test_requestable_part_items.py -v`
- [ ] **Step 3: Implement codecs, runtime dispatch, `MetadataProviderService` methods, `RequestablePartItem`, and update fakes in `tests/request_host.py` / `tests/test_requestable_modules.py`.**
- [ ] **Step 4: Verify:** `uv run pytest tests/test_requestable_part_items.py tests/test_requestable_modules.py tests/test_plugin*.py -v && uv run ty check src/solarr/plugins src/solarr/media tests/request_host.py`
- [ ] **Step 5: Commit:** `git add src/solarr/plugins src/solarr/media tests/request_host.py tests/test_requestable_modules.py tests/test_requestable_part_items.py && git commit -m "feat(plugins,media): add browse/bridge plugin codecs and RequestablePartItem projection"`

---

### Task 4: Shared TMDB→TVDB resolver, `RequestBrowser` discovery/search/backdrop/part-items, and `RequestService` bridge support

**Files:**
- Modify: `src/solarr/library/artwork.py` (add `fanart_url_of(metadata: MetadataResult) -> str`)
- Modify: `src/solarr/requests/browsing.py`
- Modify: `src/solarr/requests/service.py` (share resolver so `POST /api/v1/requests` resolves bridged TMDB series cleanly — C1)
- Test: `tests/test_request_browsing_discovery.py`

**Interfaces:**
- Consumes: `MetadataProviderService.browse`, `supports_browse`, `bridge_identifier`, `RequestableModule.request_part_items` (Task 3).
- Produces:
  - Shared `resolve_requestable(providers, descriptor, identifier, *, answers, bridge_cache)` helper: tries native `resolve_with_provider` first; on `UnservedNamespace` calls `bridge_identifier`; resolves native ID keeping the native provider's `instance_key`; overlays ONLY missing `fanart` and `trailer_id` (NEVER merges identifiers); caches `(source_id -> native_id)` in bounded LRU; returns a read-only `MetadataBridgeResult` when bridged with no native ID; raises `SourceUnavailable` on bridge transport failure.
  - `FoundTitle(candidate, holding, request_status: RequestStatus | None = None)`
  - `BrowsedFeed(items: tuple[FoundTitle, ...], has_more: bool, unsupported_kinds: tuple[str, ...], unavailable_kinds: tuple[str, ...])`
  - `RequestableTitle` gains `requestable: bool = True` and `has_backdrop: bool = False`.
  - `RequestBrowser.browse(user_id, kind, feed, page=1) -> BrowsedFeed`
  - `RequestBrowser.search(user_id, kind, term) -> tuple[FoundTitle, ...]` (accepts `kind="all"`, computes `request_status`, remembers backdrops)
  - `RequestBrowser.part_items(user_id, kind, identifier, part_key) -> tuple[RequestablePartItem, ...]`
  - `RequestBrowser.backdrop(user_id, kind, identifier) -> Artwork`
  - `request_status` rollup precedence: `downloading > searching > on_hold > partly_available > not_found_yet > not_out_yet > available` (excluding `removed`; whole-title `Available` comes strictly from `holding.status == "available"`).

- [ ] **Step 1: Write failing tests** in `tests/test_request_browsing_discovery.py` covering Review Focus #1 (discover TMDB series → open → `RequestService.request()` with TMDB ID → request again via TVDB ID = 1 library title, 1 quota charge), #4 (multi-season `request_status` rollup precedence + Season 1 available does not mark series Available), #5 (missing `tvdb_id` returns `requestable=False` summary on `title()` and `not_requestable` on `request()`; bridge failure raises `SourceUnavailable`; unsupported kind lands in `unsupported_kinds`), `browse()` paging & interleaving, `search(kind="all")`, `part_items()`, and `backdrop()`.
- [ ] **Step 2: Run test to verify failure:** `uv run pytest tests/test_request_browsing_discovery.py -v`
- [ ] **Step 3: Implement shared resolver, `RequestBrowser` extensions, and `RequestService._resolve` integration.**
- [ ] **Step 4: Verify:** `uv run pytest tests/test_request_browsing_discovery.py tests/test_request_*.py -v && uv run ty check src/solarr/requests src/solarr/library`
- [ ] **Step 5: Commit:** `git add src/solarr/library/artwork.py src/solarr/requests tests/test_request_browsing_discovery.py && git commit -m "feat(requests): add shared bridge resolver, paged discovery, backdrops, and part items"`

---

### Task 5: Native API routes, CSP `frame-src`, isolation/CLI/contract tests, and OpenAPI/SDK/TS client regeneration

**Files:**
- Modify: `src/solarr/api/requests.py`
- Modify: `src/solarr/api/http/frontend_cache.py` (add `frame-src https://www.youtube-nocookie.com`)
- Modify: `tests/test_native_contract.py` (exempt `readRequestableBackdrop`), `tests/test_accounts.py` (`_REQUESTER_REACHES` + permission map), `tests/test_cli_sync.py` (`NO_COMMAND`), `tests/test_frontend_host.py` (assert CSP `frame-src`)
- Regenerate: `src/solarr/openapi.json`, `packages/sdk-python/`, `frontend/src/api/generated/`
- Test: `tests/test_requests_discovery_api.py`

**Interfaces:**
- Consumes: Task 4 `RequestBrowser` and `RequestService`.
- Produces:
  - `GET /api/v1/requests/discover` (`discoverRequestable`) → `DiscoverRequestableResponse(items, has_more, unsupported_kinds, unavailable_kinds)`
  - `GET /api/v1/requests/search` (`searchRequestable`) accepting `kind="all"`
  - `GET /api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop` (`readRequestableBackdrop`) → `image/*`
  - `GET /api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items` (`listRequestablePartItems`) → `list[RequestablePartItemResponse]`
  - Extended `RequestCandidateResponse` (`rating`, `has_backdrop`, `request_status`) and `RequestableTitleResponse` (`requestable`, `has_backdrop`, validated `trailer_id`, `certification`, `status`, `network`, `studio`, `publisher`, `abridged`, `rating_votes`, `collection_title`, `theatrical_release`, `digital_release`, `physical_release`).

- [ ] **Step 1: Write failing API, CSP, and isolation tests** in `tests/test_requests_discovery_api.py` and `tests/test_frontend_host.py` covering Review Focus #1 (POST discovered TMDB series end-to-end), #2 (`requests_off` 403 + non-requester 403 on all new routes), #3 (CSP `frame-src https://www.youtube-nocookie.com` + invalid `trailer_id` dropped), #5 (`unsupported_kinds`, `requestable=False`), and zero remote URLs in JSON responses.
- [ ] **Step 2: Run test to verify failure:** `uv run pytest tests/test_requests_discovery_api.py tests/test_frontend_host.py -v`
- [ ] **Step 3: Implement routes, models, CSP update, and update `test_native_contract.py`, `test_accounts.py`, `test_cli_sync.py`.**
- [ ] **Step 4: Regenerate contracts and verify:**
  ```bash
  uv run python tools/export_native_openapi.py
  uv run python tools/generate_python_sdk.py
  cd frontend && npm run generate:api && cd ..
  uv run pytest tests/test_requests_discovery_api.py tests/test_native_contract.py tests/test_accounts.py tests/test_cli_sync.py tests/test_frontend_host.py -v
  uv run ty check && uv run ruff check
  ```
- [ ] **Step 5: Commit:** `git add src/solarr/api src/solarr/openapi.json packages/sdk-python frontend/src/api/generated tests/ && git commit -m "feat(api): expose request discovery, backdrops, part items, and trailer CSP"`

---

### Task 6: Owned `BottomSheet` UI primitive, frontend API adapters, TanStack queries, URL state, and i18n

**Files:**
- Create: `frontend/src/ui/bottom-sheet.tsx`
- Modify: `frontend/src/ui/index.ts`
- Modify: `frontend/src/api/artwork.ts`, `frontend/src/api/reads.ts`, `frontend/src/api/queries.ts`
- Modify: `frontend/src/routing/state.ts`, `frontend/src/routes/requests.index.tsx`
- Modify: `frontend/src/i18n/catalog.ts` (and compile catalogs)
- Test: `frontend/src/api/requests-discovery.test.ts`

**Interfaces:**
- Consumes: regenerated SDK operations from Task 5.
- Produces:
  - `BottomSheet({ isOpen, onOpenChange, title, children })` in `frontend/src/ui` (React Aria `ModalOverlay` + `Modal` + `Dialog`, bottom-anchored sheet with drag handle, `Escape` closes, focus trapped & restored, `prefers-reduced-motion` safe).
  - `requestableBackdropUrl(kind, namespace, value): string` in `artwork.ts`.
  - `DiscoveryFeed = 'trending' | 'popular' | 'upcoming' | 'top_rated'`, `DiscoverResult`, `RequestablePartItem`, enriched `RequestCandidate` & `RequestableTitle` in `reads.ts`.
  - `discoverRequestableQuery(kind, feed, page)` and `requestablePartItemsQuery(kind, namespace, value, partKey)` (with `refetchInterval: false` — on-demand, never polled!) in `queries.ts`.
  - `RequestsSearch` extended with `feed?: DiscoveryFeed`, `hideAvailable?: boolean`.

- [ ] **Step 1: Write failing tests** in `frontend/src/api/requests-discovery.test.ts` verifying `requestableBackdropUrl`, `discoverRequestableQuery` & `requestablePartItemsQuery` (confirming no polling interval), `RequestsSearch` normalization, and `BottomSheet` keyboard `Escape` dismissal.
- [ ] **Step 2: Run test to verify failure:** `cd frontend && npx vitest run src/api/requests-discovery.test.ts`
- [ ] **Step 3: Implement `bottom-sheet.tsx`, API adapters, queries, routing state, and i18n keys.**
- [ ] **Step 4: Verify:** `cd frontend && npm run i18n:compile && npx vitest run src/api/requests-discovery.test.ts`
- [ ] **Step 5: Commit:** `git add frontend/src/ui frontend/src/api frontend/src/routing frontend/src/routes/requests.index.tsx frontend/src/i18n && git commit -m "feat(frontend): add BottomSheet primitive, discovery queries, and URL state"`

---

### Task 7: Shared `DiscoveryCard`, `QuickInspect` (desktop drawer + mobile/tablet sheet), and click-to-load `TrailerModal`

**Files:**
- Create: `frontend/src/features/requests/discovery-card.tsx`
- Create: `frontend/src/features/requests/quick-inspect.tsx`
- Create: `frontend/src/features/requests/trailer-modal.tsx`
- Test: `frontend/src/features/requests/quick-inspect.test.tsx`

**Interfaces:**
- Consumes: `BottomSheet` (Task 6), `RequestCandidate`, `RequestableTitle`, `requestablePosterUrl`, `requestableBackdropUrl`, `requestableTitleQuery`, `useRequestTitle`.
- Produces:
  - `DiscoveryCard({ candidate, isSelected, onSelect })` — 2:3 poster card using semantic tokens; top-left status badge follows C4 precedence (only title-level `holding.status === 'available'` shows `Available`; in-flight `requestStatus` beats `partly_available`; unrequested stays badge-free).
  - `QuickInspect({ candidate, mode: 'drawer' | 'sheet', onClose, onWatchTrailer, from })` — renders as right-hand panel at `mode="drawer"` (≥ 64rem) or inside `BottomSheet` at `mode="sheet"` (< 64rem, covering both 768px tablet and phone); hydrates `requestableTitleQuery`, handles `requestable === false` ("Can't be requested yet"), 1-click Request, and `Full page & episode guide` link.
  - `TrailerModal({ isOpen, title, trailerId, onClose })` — zero `<iframe>` elements until `Play trailer` is clicked, then mounts `https://www.youtube-nocookie.com/embed/${trailerId}` with `referrerPolicy="strict-origin-when-cross-origin"`, plus `Open on YouTube` link.

- [ ] **Step 1: Write failing tests** in `frontend/src/features/requests/quick-inspect.test.tsx` covering Review Focus #3 (zero iframes before `Play trailer`, `youtube-nocookie.com` after click, `Escape` closes), #4 (card badge precedence, single available season does not show `Available`), #5 (`requestable === false` shows "Can't be requested yet"), and both `drawer` and `sheet` modes.
- [ ] **Step 2: Run test to verify failure:** `cd frontend && npx vitest run src/features/requests/quick-inspect.test.tsx`
- [ ] **Step 3: Implement `discovery-card.tsx`, `quick-inspect.tsx`, and `trailer-modal.tsx`.**
- [ ] **Step 4: Verify:** `cd frontend && npx vitest run src/features/requests/quick-inspect.test.tsx`
- [ ] **Step 5: Commit:** `git add frontend/src/features/requests/discovery-card.tsx frontend/src/features/requests/quick-inspect.tsx frontend/src/features/requests/trailer-modal.tsx frontend/src/features/requests/quick-inspect.test.tsx && git commit -m "feat(frontend): add discovery card, quick-inspect drawer/sheet, and trailer modal"`

---

### Task 8: Redesigned Discovery Feed page (Desktop editorial grid + Mobile swipeable pager & thumb-zone dock)

**Files:**
- Create: `frontend/src/features/requests/mobile-feed-pager.tsx`
- Modify: `frontend/src/features/requests/my-requests-page.tsx`
- Modify: `frontend/src/features/requests/my-requests-page.test.tsx`

**Interfaces:**
- Consumes: `discoverRequestableQuery`, `searchRequestableQuery`, `myRequestsQuery`, `remainingRequestsQuery`, `BottomSheet` (Task 6); `DiscoveryCard`, `QuickInspect`, `TrailerModal` (Task 7).
- Produces:
  - `MobileFeedPager({ feeds, activeFeed, onChangeFeed, renderPane })` — horizontal `scroll-snap-type: x mandatory` pager with live sliding amber underline indicator synced to scroll ratio, tap-to-switch tab buttons, dismissible first-visit swipe hint (`localStorage`), and instant snap under `prefers-reduced-motion`.
  - Updated `MyRequestsPage`:
    - ≥ 48rem: unified top bar (search + kind segmented control + `My requests · N` toggleable panel), restrained Spotlight from discovery response (hidden while searching), single filter row (`Trending`, `Popular`, `Coming soon`, `Top rated` + `Hide available` + per-kind quota breakdown under `All`), paged poster grid (`Load more` when `hasMore`), right-hand Quick-Inspect drawer at ≥ 64rem / `BottomSheet` at 48rem–64rem.
    - < 48rem: minimal header (`Discover` + quota + `My requests · N`), `MobileFeedPager` over 2-column poster grid, sticky thumb-zone bottom dock (Search + `Filters` button with active count badge), Filter `BottomSheet`, and Quick-Inspect `BottomSheet`.
    - Graceful handling of `unsupported_kinds` (calm search prompt, no error) and `unavailable_kinds` (inline retry banner without hiding working kinds).

- [ ] **Step 1: Write failing tests** in `frontend/src/features/requests/my-requests-page.test.tsx` covering discovery grid + Spotlight + `Load more` pagination + `Hide available`, per-kind quota under `All`, `kind="all"` search, `unsupported_kinds` calm fallback, Quick-Inspect open/close (`Escape`), and `MobileFeedPager` tab switching + swipe hint dismissal.
- [ ] **Step 2: Run test to verify failure:** `cd frontend && npx vitest run src/features/requests/my-requests-page.test.tsx`
- [ ] **Step 3: Implement `mobile-feed-pager.tsx` and update `my-requests-page.tsx`.**
- [ ] **Step 4: Verify:** `cd frontend && npx vitest run src/features/requests/my-requests-page.test.tsx`
- [ ] **Step 5: Commit:** `git add frontend/src/features/requests/mobile-feed-pager.tsx frontend/src/features/requests/my-requests-page.tsx frontend/src/features/requests/my-requests-page.test.tsx && git commit -m "feat(frontend): redesign requests page with discovery feed, quick-inspect, and mobile swipe tabs"`

---

### Task 9: Upgraded Stage Media Item Page, ADR/DESIGN/docs amendments, changelog, and full verification

**Files:**
- Modify: `frontend/src/features/requests/request-title-page.tsx`
- Modify: `frontend/src/features/requests/request-title-page.test.tsx`
- Modify: `docs/adr/0038-host-owned-artwork.md`, `docs/adr/0094-requester-role.md`, `DESIGN.md`, `docs/plugins.md`
- Create: `docs/changelog/requests-discovery-and-detail.md`

**Interfaces:**
- Consumes: enriched `RequestableTitle`, `requestableBackdropUrl`, `requestablePartItemsQuery` (Task 6), `TrailerModal` (Task 7).
- Produces: upgraded `RequestTitlePage` with backdrop stage fading into `--solarr-surface-raised`, overlapping poster, hero Request CTA (or "Can't be requested yet" when `requestable === false`), `Watch trailer` trigger (`TrailerModal`), horizontal Season switcher loading on-demand Episode Guide rows (`requestablePartItemsQuery`), mobile sticky bottom Request bar for selected seasons, Movie release timeline (`Theatrical` / `Digital` / `Physical`), and Audiobook edition credits.

- [ ] **Step 1: Write failing tests** in `frontend/src/features/requests/request-title-page.test.tsx` covering backdrop stage + fallback, Review Focus #3 (zero iframes before Play), Review Focus #5 (`requestable === false` shows "Can't be requested yet"), Season switching fetching `requestablePartItemsQuery` on demand and displaying episode code/title/airDate/runtime/overview, and Movie release timeline.
- [ ] **Step 2: Run test to verify failure:** `cd frontend && npx vitest run src/features/requests/request-title-page.test.tsx`
- [ ] **Step 3: Implement `request-title-page.tsx`, amend `ADR-0038`, `ADR-0094`, `DESIGN.md`, `docs/plugins.md`, and add `docs/changelog/requests-discovery-and-detail.md`.**
- [ ] **Step 4: Run full verification suite:**
  ```bash
  uv run pytest
  uv run ty check && uv run ruff check
  cd frontend && npm run i18n:compile && npx vitest run && npx vp run check && cd ..
  ```
  Plus `tools/ui_verify.py` across all five `DESIGN.md` breakpoints (`320`, `390`, `768`, `1024`, `1440`) in light, dark, and high-contrast themes (verifying zero horizontal overflow, keyboard focus, axe accessibility, and trailer modal against the served build).
- [ ] **Step 5: Commit:** `git add frontend/src/features/requests/request-title-page.tsx frontend/src/features/requests/request-title-page.test.tsx docs/ && git commit -m "feat(frontend): upgrade request title page with backdrop stage, episode guide, and trailers"`
