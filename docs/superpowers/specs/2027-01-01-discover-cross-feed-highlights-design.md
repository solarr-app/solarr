# Discover Cross-Feed Highlights Design

## Intent & Why

On the Requests Discover page, `DiscoverySpotlight` sits above the `Trending / Popular / Upcoming / Top rated` feed pills — visually framing it as a highlight for the whole media tab — yet today it clones the first 5 titles from `trending` page 1. That duplicates the first row of the Trending grid immediately underneath and leaves the spotlight stuck on Trending even when browsing other feeds.

Turning the spotlight into **Cross-feed highlights** makes it a front-page showcase of all four discovery feeds: 1 top requestable pick from each feed, labeled with *why* it is featured, smoothly animated with gentle auto-rotation, and linking directly to the title page.

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Feature up to 4 slides — 1 unique pick each from `Trending`, `Upcoming`, `Top rated`, and `Popular`.
  - Prefer titles the user does not already have (and hasn't already requested) with a wide backdrop, falling back gracefully when a feed only has held titles (while strictly excluding available titles when **Hide available** is on).
  - Fetch the active feed first and load the remaining feeds **one at a time** (concurrency 1) so the 4-slot metadata provider pool (`src/solarr/plugins/runtime.py`) is never saturated.
  - Label each slide with its source feed (`Trending`, `Upcoming`, `Top rated`, `Popular`) as plain subordinate text aligned with the conditional status badge.
  - Render progressively as feeds resolve without jumping the displayed title or shifting the grid below, and without making extra title-detail requests when turning slides.
  - Auto-rotate across slides (8s) with a smooth backdrop/content transition and active-dot progress fill, respecting hover, keyboard focus, hidden tabs, `prefers-reduced-motion`, and WCAG 2.2.2 Pause/Play controls.
- **Non-goals:**
  - Adding a new backend endpoint, OpenAPI schema, SDK method, or CLI command.
  - Library-personalized recommendations or admin-pinned picks (can move curation server-side later if those are added).
  - Removing highlighted titles from the canonical poster grid below.
  - Showing the spotlight on narrow mobile layouts or while searching.
- **Anti-goals:**
  - Do not fire all 4 discover feeds in parallel on a cold Discover load (would occupy all 4 metadata provider slots and reject concurrent searches/title reads).
  - Do not issue extra feed requests for search-only kinds (e.g., when the active feed reports `unsupportedKinds` and no items).
  - Do not show the same title twice across spotlight slides (including Audible, where Trending and Popular share a `BestSellers` sort).
  - Do not advance slides under the user's pointer or keyboard focus, or interrupt screen readers during automatic turns.

## Constraints

- Uses the existing `/api/v1/requests/discover` endpoint via `discoverRequestableQuery` (no backend contract changes), reusing the exact query keys shared with `DiscoveryFeedList`.
- Metadata provider concurrency ceiling is 4 calls per provider (`POOLS["metadata provider"] = 4` in `src/solarr/plugins/runtime.py`; 5th call fails immediately with `PluginUnavailable`).
- Follows `DESIGN.md` semantic tokens, plain-text metadata vs operational status pills, backdrop wash contrast, and WCAG 2.2 AA / `prefers-reduced-motion`.
- Preserves direct navigation from **View details** (`RequestTitleLink` with `from={view.asked}`) to `/requests/$kind/$namespace/$value`, keeping button-link wrapping aligned with `Button` (`whitespace-normal break-normal`).

## Approaches Considered

1. **Approach A — Client-side composition over existing 4 discover feeds with bounded sequential warmup (Picked):**
   `DiscoverySpotlight` reads the active feed first (sharing the in-flight query with `DiscoveryFeedList`), then once that settles (and isn't search-only), fetches the remaining 3 feeds one at a time via `useQueries` (`enabled` chained sequentially). A pure selector chooses 1 unique pick per feed.
   - *Trade-off:* Remaining 3 slides populate sequentially (~1–2s total on a cold cache) instead of all at once, and curation logic lives in the frontend.
   - *Why picked:* Zero API/OpenAPI/SDK/CLI churn, uses at most 1 metadata provider slot at a time, skips extra calls for search-only kinds, paints slide 1 immediately, and pre-warms TanStack Query's cache so clicking *Popular*, *Upcoming*, or *Top rated* below opens instantaneously.
2. **Approach B — Dedicated backend endpoint (`GET /api/v1/requests/highlights`):**
   Composes the 4 feeds in `browsing.py` and returns highlight slides in one HTTP response.
   - *Trade-off:* Single browser HTTP call and server-owned curation, but adds backend + OpenAPI + SDK + CLI surface area and does not warm the client cache for the feed pills below.

## Design Decisions

### 1. Bounded Sequential Feed Loading
- Feed display order is always `['trending', 'upcoming', 'top_rated', 'popular']`.
- Fetch order prioritizes `activeFeed` (from `view.feed`), followed by the remaining feeds in canonical order.
- Each background feed query has `enabled` gated on the prior fetch finishing (`!prior.isPending`), and all background fetches stay disabled if the active feed settled as search-only (`items.length === 0 && unsupportedKinds.length > 0 && unavailableKinds.length === 0`).
- Partial failures are isolated: if one feed errors, the remaining successful feeds still produce slides.

### 2. Cross-Feed Selection & Progressive Stability (`selectSpotlightSlides`)
- **Availability filter:** When `hideAvailable` is true, exclude `isAvailable(item)` upfront.
- **Deduplication:** Walk `['trending', 'upcoming', 'top_rated', 'popular']` in canonical order, skipping titles whose `candidateKey` was already chosen by an earlier feed. (This guarantees unique spotlight slides; a title highlighted from one feed may still appear somewhere in another feed's grid.)
- **Per-feed preference heuristic** (discover candidates do not carry a `requestable` flag, so we prefer unowned/unrequested titles, preserving feed rank within each tier):
  1. Not available, no active request (`requestStatus === null`), and `hasBackdrop`
  2. Not available, no active request (no backdrop)
  3. Not available (actively requested) and `hasBackdrop`
  4. Not available (actively requested, no backdrop)
  5. Available and `hasBackdrop` (only reachable when `hideAvailable` is false)
  6. Any remaining unique title
- **Active slide stability:** Track the currently viewed slide by `candidateKey` (plus last index as fallback). When a later feed resolves and shifts that title to an earlier feed slot, keep showing the same title (allowing its feed label and dot index to update smoothly). If toggling `Hide available` removes it, fall back deterministically to the clamped index.
- **Empty / pending / single-slide states:**
  - While `slides.length === 0` and any query is still pending: render the fixed-height placeholder frame.
  - Once all queries settle with `slides.length === 0`: render `null`.
  - When `slides.length === 1`: hide the turner controls (Pause/Play, arrows, dots).

### 3. Slide Presentation & Animation
- **Feed eyebrow:** Plain translated text (`feedLabelKeys[slide.feed]`: `Trending`, `Upcoming`, `Top rated`, `Popular`) rendered as subordinate label text (`text-label font-medium uppercase tracking-wide text-fg-secondary`) on the same baseline row as the conditional `TitleStateBadge` (reserving pill styling for operational status per `DESIGN.md`).
- **Fixed layout stability:** Clamp title (2 lines) and overview (2 lines) inside a consistent frame height so rotating between slides with/without status badges, ratings, or long translations does not shift the feed pills or poster grid below.
- **Slide transition animation (`motion-safe`):**
  - Crossfade backdrop transitions smoothly between slides (keeping the readable surface wash intact at all times).
  - Subtle horizontal slide + fade entrance for poster & text content keyed by slide identity (directional based on forward/backward turn), using Solarr's motion tokens (`--solarr-duration-base` / `--solarr-ease-standard`).
  - Subtle progress fill inside the active dot indicator showing time remaining in the 8s cycle, paused smoothly when rotation pauses.
  - Under `prefers-reduced-motion: reduce`, all slide animations and progress motion resolve cleanly to zero and auto-rotation is disabled.

### 4. Auto-Rotation & Accessibility (WCAG 2.2.2 / WAI Carousel)
- Advances automatically every **8 seconds** when `slides.length >= 2`, except when:
  - paused via the Pause/Play button,
  - pointer is hovering over the spotlight,
  - keyboard focus is inside the spotlight,
  - `document.hidden` is true, or
  - `prefers-reduced-motion: reduce` is active.
- **Turner pill controls:**
  - **Pause / Play** icon button placed **first** in keyboard order inside the turner pill, always visible at all widths where the spotlight renders (including widths below `@2xl` where Previous/Next chevrons hide).
  - Previous chevron, slide dots (`aria-current="true"` on active), Next chevron.
  - Manual clicks on Previous, Next, or a dot reset the 8s countdown timer.
- **Screen-reader live region:** Keep a persistent `sr-only` `aria-live="polite"` region that updates **only** on manual turns (e.g., `Trending: Title 2026`), leaving automatic turns silent so screen readers are never interrupted.

### 5. Spotlight Nav Fix Polish
- Add `whitespace-normal break-normal` to `linkButtonClass` in `frontend/src/features/requests/request-cells.tsx` so button-styled links match `Button` word-wrapping.
- Strengthen the spotlight navigation test in `frontend/src/features/requests/my-requests-page.test.tsx` (successful title response, verify QuickInspect does not open, verify `kind` + `hideAvailable` preserved on return).

## Left to the Builder

- Adding a minimal `pause` glyph to `frontend/src/ui/icon.tsx` (reusing existing `play`) and i18n keys (`requests.spotlight.pause`, `requests.spotlight.play`, `requests.spotlight.announced`) + compiled catalogs (`i18n:extract` / `i18n:compile`).
- Keyframe definitions in `frontend/src/design/tokens.css` (or `index.css`) respecting `@media (prefers-reduced-motion: reduce)`.
- Updating existing spotlight/discover tests in `frontend/src/features/requests/my-requests-page.test.tsx` (including sequential feed loading, cache reuse, slide stability, auto-rotate pause rules, and scoped "no extra title-detail reads" assertions) plus focused Playwright verification via `tools/ui_verify.py` (desktop/tablet grid-stability check and screenshot inspection).
