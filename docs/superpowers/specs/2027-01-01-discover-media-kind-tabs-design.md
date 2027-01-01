# Discover Media-Type Tabs Design

## Intent & Why

The current multi-select media-type filter popover on Requests Discover (Movies / TV / Audiobooks, defaulting to "All") feels awkward: when browsing or searching for something to request, users almost always know which media type they want. Treating media type as a tucked-away multi-select filter makes it easy to lose track of what you're browsing, buries the switcher inside a bottom sheet on phones, and creates an awkward mixed "All" state when search-only media types like Audiobooks are enabled.

Replacing it with a prominent, single-select section tab bar at the top of Discover makes the active media type unmistakable and simplifies both desktop and mobile controls.

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Remove multi-select and the "All" option from Discover; always display one active media type (e.g., Movies, TV, or Audiobooks) when 2+ types are allowed.
  - Elevate the media-type switcher into a pronounced, always-visible section tab bar at the top of Discover on both desktop and mobile.
  - Keep the top-level Requests shell navigation unchanged (`Discover`, `My Requests` / `All Requests`, `Calendar`).
  - Simplify mobile filtering by removing the media-type picker from the filter bottom sheet.
  - Decouple `My Requests` / `All Requests` so your requests list can still show all media types at once.
- **Non-goals:**
  - Changing backend `/api/v1/requests/discover` or `/api/v1/requests/search` contracts (they already accept a single kind).
  - Adding browse feeds for Audiobooks (they remain search-only).
  - Changing the operator Library or Add pages.
- **Anti-goals:**
  - Do not promote Movies / TV / Audiobooks into the Requests shell header (keeps top nav focused on tasks).
  - Do not hide the media-type switcher behind a dropdown, popover, or mobile bottom sheet.
  - Do not drop the user's active search query when switching media types mid-search.

## Constraints

- **Backward-compatible URLs and saved preferences:** Existing links with `?kind=all` or `?kind=movie,series`, and saved `pageViews.requests.kinds` arrays with multiple entries or `null`, must resolve cleanly to a single valid allowed kind without backend schema changes.
- **Single-kind permission:** When a user is only allowed one media type, omit the tab bar (nothing to switch between).
- **Accessibility & design system:** Use Solarr's semantic tokens (`tokens.css`), React Aria `Tabs` keyboard navigation, and accessible names/icons.

## Approaches Considered

1. **Option A — Full-width underline section tabs at the top of Discover (Picked):**
   Standard underline tabs (`Movies`, `TV`, `Audiobooks`, with icons) across a full-width rule above Search, with the weekly quota right-aligned on desktop.
   - *Trade-off:* Adds one dedicated row (~44px) above Search, pushing the Spotlight slightly lower, in exchange for a crisp two-tier hierarchy (underline tabs = media type; pills below = feed) that matches Solarr's existing `SectionNav` / `Tabs` language.
   - *Why picked:* Feels cleanest and most cohesive with the rest of Solarr while making the active media type immediately obvious on both desktop and mobile.
2. **Option B — Prominent segmented switcher paired beside Search:**
   High-contrast amber segmented control inline to the left of the search input on desktop, full-width above Search on mobile.
   - *Trade-off:* Keeps Spotlight higher above the fold, but feels more like a search-scope toolbar control than a page section mode and gets tight on medium widths with 3 kinds.
3. **Option C — Heading-scale mode tabs:**
   Same top-of-page slot as Option A, styled at page-heading typography scale.
   - *Trade-off:* Maximum visual prominence, but introduces bespoke tab typography that diverges from Solarr's standard `Tabs` visual language.

## Design Decisions

### 1. Discover Section Bar (Option A)
- **Desktop:** Full-width underline tab bar (`Movies`, `TV`, `Audiobooks` in host order, each with a media-kind icon) sits at the top of Discover above `RequestSearch`. The active media type's `WeeklyQuota` sits right-aligned on the same bar (single concise line, since only one kind is active).
- **Mobile:** The same underline tab bar sits visibly at the top of Discover (equal-width or horizontally scrollable tabs) above the sticky search bar — never hidden inside `PhoneFilterBar`'s bottom sheet. `WeeklyQuota` stays above the tabs as today.
- **One allowed kind:** Hide the tab bar; show `WeeklyQuota` and `RequestSearch` directly.

### 2. Search & Mobile Bar Simplification
- **Kind-aware search placeholder:** Adapts to the active media type (e.g., `"Search movies…"`, `"Search TV shows…"`, `"Search audiobooks…"`).
- **Query persistence on switch:** Switching tabs while a search query is active preserves the query and re-runs the search against the newly selected media type.
- **Mobile `Hide available` control:** With media-type switching out of the filter sheet, `Hide available` is the only remaining discovery filter on mobile. Replace the filter sheet trigger on Discover with a direct toggle button next to the search input (no bottom sheet needed for a single boolean).

### 3. Single-Kind State, Defaults & Search-Only Kinds
- **`useRequestsView` (`frontend/src/features/requests/use-requests-view.ts`):**
  - Replace `isAll`, `kinds: readonly string[]`, `selectAllKinds`, and `toggleKind` with single-kind `kind: string` and `selectKind: (kind: string) => void` (passing `[kind]` to `apiKinds`).
  - **Resolution order:**
    1. First valid allowed kind parsed from `asked.kind` (splitting on `,` so legacy `?kind=movie,series` resolves to `movie`; `?kind=all` falls through).
    2. First valid allowed kind from saved `pageViews.requests.kinds`.
    3. First allowed and set-up kind in host order, falling back to the first allowed kind.
  - **Persistence:** `selectKind(next)` remembers `[next]` in `pageViews.requests.kinds` (keeping the existing preference schema) and updates `?kind=<next>` in the URL.
- **Search-only kinds (Audiobooks):** When the active kind has no browse feeds (or is not set up), Spotlight and feed controls stay out of the way cleanly, letting the search bar and search-only prompt (or not-set-up notice) own the page.

### 4. My Requests / All Requests (`my-requests-panel.tsx`)
- Decouple `FilteredRequests` from Discover's switcher.
- Keep an `"All"` option on the requests list (since viewing all pending/available requests together is useful), using a simple single-select control (e.g., `Select` or single-select pills) instead of the removed multi-select checkbox popover.

## Left to the Builder

- Exact icon selection from `frontend/src/ui/icon.tsx` (adding a minimal movie/tv/audiobook glyph if not already present) and responsive padding/spacing details.
- i18n message keys for per-kind search placeholders and any mobile toggle label.
- Updating unit tests (`my-requests-page.test.tsx`, `my-requests-panel` tests) and running focused browser verification (`tools/ui_verify.py`) across desktop and mobile viewports.
