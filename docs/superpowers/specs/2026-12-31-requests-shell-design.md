# Standalone Requests Shell Design

**Date:** 2026-12-31
**Status:** Proposed

## Intent & Why

When an admin opens `/requests`, the page currently renders inside the full operator `AppShell`: full admin sidebar, global `ShellCommandPalette` search bar (creating nested search bars right above `/requests`'s own `RequestSearch`), `ActivityCenter`, `RemovalNotices`, and the `Live` status pill. That makes `/requests` feel crowded and out of place.

`/requests` should feel like a separate, consumer-style requesting app — clean, focused on discovering and requesting media — for both Requesters and Admins, with a clear way for Admins to jump back to the admin console.

## Goals

- Give `/requests` and `/requests/$kind/$namespace/$value` a dedicated top-bar `RequestsShell` with no operator sidebar, no global command palette, no `ActivityCenter`, no `RemovalNotices`, and no `Live` indicator.
- Use the same `RequestsShell` for Requesters across all of their pages (`/requests`, `/requests/$kind/$namespace/$value`, `/calendar`, `/preferences`, and `RequestsOffPage` / `NotFoundPage`), replacing their nearly empty 2-item sidebar.
- Keep one unified experience on `/requests` for both roles: **Discover** and **Requests** (Requesters see My Requests; Admins see All Requests) live directly in the top bar, removing the redundant `Requests` page heading and nested tab strip.
- Give non-Requesters (Admins / Viewers) a clear link in the top bar to return to the admin console (their start page / Library).
- Preserve `RequestNotices` toasts, `AccountMenu`, accessibility landmarks (skip-to-content, `h1`, focus/scroll behavior), and the existing mobile `PhoneFilterBar` sticky positioning (`--shell-bar-h`).

## Non-Goals

- Splitting the admin's "All Requests" list out into a separate admin sidebar page (stays in `/requests?tab=requests`).
- Moving the discovery search input into the top bar or reworking mobile `DiscoveryBar`.
- Changing backend APIs, permissions, or route-level requester access guards.
- Changing how `/calendar` or `/preferences` render for Admins (for Admins, `/calendar` is the full library calendar and stays in `AppShell`).

## Anti-Goals

- Nested search bars or duplicate tab/nav rows on `/requests`.
- Tearing down the admin SSE change feed (`useChangeFeed`) on brief hops into `/requests` (keep it mounted in `Shell` so background notices are not lost when returning to the admin app; simply do not render admin chrome in `RequestsShell`).

## Constraints

- `PhoneFilterBar` sticks at `top: var(--shell-bar-h, 3.5rem)`, so `RequestsShell` must publish `--shell-bar-h` via `ResizeObserver` on its sticky header just like `AppShell`.
- `useHeldPlace()` in `my-requests-page.tsx` currently scrolls `element.closest(pageScrollSelector)`; with document scrolling in `RequestsShell`, it must fall back to `globalThis.scrollBy({ top: moved })`.
- Prerender/hydration discipline in `__root.tsx` remains unchanged (nothing route-dependent before hydration).

## Approaches Considered

1. **Dedicated top-bar `RequestsShell` (Chosen):** A lightweight top-bar shell (brand, inline `Discover` / `Requests` / Requester `Calendar` links, `Admin` return link for non-Requesters, `RequestNotices`, `AccountMenu`) with no sidebar. Gives `/requests` a genuinely separate app feel, removes the redundant `Requests` heading and tab strip, and leaves existing desktop/mobile search and filter controls intact.
2. **Top-bar `RequestsShell` with search in the header:** Same top bar, plus moving `RequestSearch` into the sticky header so search is available from any requesting page. Rejected because it couples shell state to discovery search state and requires reworking mobile's sticky `DiscoveryBar`.
3. **Minimal `AppShell` mode (keep sidebar):** Add a `requests` mode to `AppShell` that hides admin top-bar widgets and swaps in a 2-item sidebar. Rejected because it still wears the admin console's sidebar frame rather than feeling like a separate app.

## Design Decisions

- **Shell selection (`frontend/src/routes/__root.tsx`):**
  Render `RequestsShell` when the signed-in user is a Requester (all routes except `/login`), OR when the current route is `/requests` or `/requests/$kind/$namespace/$value`. All other routes for non-Requesters stay in `AppShell`.
- **Top bar layout (`frontend/src/shell/requests-shell.tsx`):**
  - **Left:** Solarr mark + brand link to `/requests` (clicking resets to Discover), followed on wide screens by inline nav links:
    - `Discover` → `/requests` (active when on `/requests` with `tab !== 'requests'`, or on `/requests/$kind/$namespace/$value`? Active on `/requests` discover tab)
    - `Requests` (with count badge when loaded, matching existing `requests.mine.button` / `requests.all.button` data) → `/requests?tab=requests`
    - `Calendar` → `/calendar` (Requesters only, when `requestsEnabled`)
  - **Right:**
    - Non-Requesters: a subtle `Admin` (or `Library` / start-page) link using `StartLink` (or direct link to `/library`) to return to the admin console.
    - `RequestNotices` slot (toasts).
    - `AccountMenu`.
  - **Narrow viewports:** Keep the top bar uncluttered by moving the nav links (and the `Admin` link for non-Requesters) into the existing `Drawer` pattern or compact responsive row, keeping brand + account menu visible in the bar.
- **`MyRequestsPage` (`frontend/src/features/requests/my-requests-page.tsx`):**
  - Remove the `<Tabs>` wrapper (`Discover` / `Requests`) since the top bar now owns switching between `discover` and `requests` via URL search (`?tab=requests`).
  - Keep an accessible `<h1>` (visually hidden on `/requests/` when `RequestsShell` is active, or `PageHeader` on `/calendar`, `/preferences`, and `RequestsOffPage`).
  - Update `useHeldPlace()` to fall back to `globalThis.scrollBy({ top: moved })` when `closest(pageScrollSelector)` is null.
- **Title detail page (`/requests/$kind/$namespace/$value`):**
  - Renders inside `RequestsShell` with its existing back link to `/requests` and `headingInPage` behavior intact.

## Left to the Builder

- Exact Tailwind spacing, active-link styling, and mobile drawer vs. inline nav breakpoint details, consistent with existing `tokens.css` and `AppShell` styling.
- Exact i18n keys and English copy for the admin return link and nav landmark labels.
- Unit/component test organization and focused browser verification via `tools/ui_verify.py`.
