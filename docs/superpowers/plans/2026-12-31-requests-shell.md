# Standalone Requests Shell Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give `/requests` and `/requests/$kind/$namespace/$value` (plus all Requester pages) a dedicated top-bar `RequestsShell` without admin sidebar, command palette, activity center, removal notices, or live indicator.

**Architecture:** Introduce a focused `RequestsShell` component in `frontend/src/shell/requests-shell.tsx` with a sticky top bar (brand, inline `Discover` / `Requests` / Requester `Calendar` nav, non-Requester `Admin` return link, `RequestNotices`, `AccountMenu`) and mobile `Drawer`. Select `RequestsShell` in `frontend/src/routes/__root.tsx` by role or `/requests` route while keeping the admin SSE feed mounted, and remove the duplicate `Discover / Requests` `<Tabs>` strip from `MyRequestsPage`.

**Tech Stack:** React 19, TanStack Router, TanStack Query, React Aria Components, Lingui i18n, Tailwind CSS (semantic tokens in `frontend/src/design/tokens.css`), Vitest + Testing Library + axe-core.

**Spec:** `docs/superpowers/specs/2026-12-31-requests-shell-design.md`

## Global Constraints

- Feature and shell code uses only semantic Tailwind tokens from `frontend/src/design/tokens.css` (no raw colors).
- `RequestsShell` must publish `--shell-bar-h` via `ResizeObserver` on its sticky `<header>` so `PhoneFilterBar` sticks cleanly below it.
- Prerender/hydration discipline in `__root.tsx` stays unchanged (nothing route-dependent before hydration).
- Admin SSE (`useChangeFeed`) remains mounted in `Shell` when an admin visits `/requests` so background notices are not dropped on return.
- Calendar nav link is shown for Requesters only (`isRequester && requestsEnabled`), omitted for Admins.
- Run frontend checks from repo root with `vp run @solarr/frontend#test` and `vp run @solarr/frontend#check`.

## Review Focus

1. Admin visiting `/requests` when `requestsEnabled` is `false` (or Viewer without `requests.view`): must not fetch or render request counts/nav links and must still hit `NotFoundPage` / `RoleRefusal`.
2. Requester when `requestsEnabled` is `false`: `RequestsOffPage` renders inside `RequestsShell` with nav links hidden, while `AccountMenu` remains usable for Preferences and Sign out.
3. Admin clicking `Admin` in `RequestsShell`: navigates to their configured start page via `StartLink` and restores `AppShell`.
4. Narrow viewport (`phone390x844`): top bar collapses nav links (and `Back to Admin` for non-Requesters) into `Drawer`, and `--shell-bar-h` keeps `PhoneFilterBar` aligned directly below the header.
5. `MyRequestsPage` with `kinds.length === 0`: renders the "nothing allowed" notice and `WholeList` with an accessible `h1` and no broken tab state.

---

### Task 1: Add i18n strings and build `RequestsShell`

**Files:**
- Modify: `frontend/src/i18n/message-manifest.ts` (and run `i18n:extract` / `i18n:compile`)
- Create: `frontend/src/shell/requests-shell.tsx`
- Create: `frontend/src/shell/requests-shell.test.tsx`

**Interfaces:**
- Consumes: `SolarrMark`, `Drawer`, `Icon` from `../ui`; `AccountMenu` from `./account-menu`; `PageHeader` from `./page-title`; `StartLink` from `./start-link`; `allRequestsQuery`, `myRequestsQuery`, `type SessionUser` from `../api/queries`; `useMediaQuery`, `wideLayoutQuery` from `../design/use-media-query`; `calendarSearchDefaults` from `../routing/state`.
- Produces:
  ```ts
  export type RequestsShellProps = {
    title: string
    children?: ReactNode
    account?: SessionUser | null | undefined
    activity?: ReactNode
    headingInPage?: boolean | undefined
    isRequester: boolean
    requestsEnabled?: boolean | undefined
    showNav?: boolean | undefined
  }
  export function RequestsShell(props: RequestsShellProps): JSX.Element
  ```

- [ ] **Step 1: Add message descriptors to `frontend/src/i18n/message-manifest.ts` and compile catalogs**

Add:
- `'shell.requests.tag'`: `'Requests'`
- `'shell.requests.admin'`: `'Admin'`
- `'shell.requests.backToAdmin'`: `'Back to Admin'`

Run: `pnpm --filter @solarr/frontend run i18n:extract && pnpm --filter @solarr/frontend run i18n:compile`
Expected: Exits 0 and updates `frontend/src/i18n/catalogs/en/messages.ts`.

- [ ] **Step 2: Write failing tests in `frontend/src/shell/requests-shell.test.tsx`**

Cover:
- Wide admin view (`/requests`): renders Solarr brand + `Requests` tag, `Discover` (active) and `All Requests` with count badge, `Admin` link (using `StartLink`), `AccountMenu`, `activity` slot, and omits `Calendar`, command palette (`shell-search`), and sidebar toggle.
- Wide admin view (`/requests?tab=requests`): marks `All Requests` active and `Discover` inactive.
- Wide requester view (`/requests`): renders `Discover`, `My Requests` with count badge, `Calendar` link, and omits `Admin` link.
- `requestsEnabled={false}` or `showNav={false}`: hides nav links and does not fetch `/api/v1/requests` or `/api/v1/requests/mine`.
- Narrow viewport (`wideLayoutQuery: false`): hides inline desktop nav and `Admin` button, shows `Drawer` trigger; opening the drawer shows `Discover`, `All Requests` / `My Requests`, `Calendar` (requester only), and `Back to Admin` (non-requester only).
- `headingInPage={false}` renders `<h1>{title}</h1>`; `headingInPage={true}` omits `<PageHeader>`.
- Passes `expectNoAccessibilityViolations`.

- [ ] **Step 3: Run tests to verify they fail**

Run: `vp run @solarr/frontend#test -- src/shell/requests-shell.test.tsx`
Expected: FAIL because `requests-shell.tsx` does not exist yet.

- [ ] **Step 4: Implement `RequestsShell` in `frontend/src/shell/requests-shell.tsx`**

- Sticky top `<header>` (`min-h-14 border-b border-border/75 bg-surface/80 backdrop-blur-md`) with `ResizeObserver` publishing `--shell-bar-h` on the outer frame `div`.
- Skip-to-content link targeting `#main-content`.
- Brand link (`Link to="/requests" search={{}}`) with `<SolarrMark className="size-8" />`, `Solarr`, and `<span className="rounded-full bg-accent-surface px-2 py-0.5 text-label text-accent">Requests</span>`.
- Request count query: `useQuery({ ...myRequestsQuery(), enabled: canShowNav && isRequester })` and `useQuery({ ...allRequestsQuery(), enabled: canShowNav && !isRequester })`, where `canShowNav = showNav && requestsEnabled`.
- Active state from `useLocation()`: `onRequestsIndex = pathname === '/requests'`, `isRequestsTab = onRequestsIndex && new URLSearchParams(searchStr).get('tab') === 'requests'`, `isDiscoverActive = onRequestsIndex && !isRequestsTab`.
- Wide layout: inline `<nav aria-label={t('shell.primaryNavigation')}>` with `Discover`, `All Requests` / `My Requests` (+ count pill), and `Calendar` (requester only, `to="/calendar" search={calendarSearchDefaults()}`). Right side: non-Requester `StartLink` styled as a subtle bordered `Admin` button with a back chevron, `data-shell-slot="activity"` for `activity`, and `AccountMenu`.
- Narrow layout: `Drawer` trigger (when `canShowNav || !isRequester`) opening the nav items + non-Requester `Back to Admin` link (`StartLink`), keeping brand + `activity` + `AccountMenu` in the top bar.
- `<main className="min-w-0 flex-1 p-3 sm:p-4 lg:p-6" id="main-content" tabIndex={-1}>` with `<div className="mx-auto grid w-full max-w-7xl gap-4">`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `vp run @solarr/frontend#test -- src/shell/requests-shell.test.tsx`
Expected: PASS.

---

### Task 2: Switch to `RequestsShell` in `__root.tsx`

**Files:**
- Modify: `frontend/src/routes/__root.tsx:160-270`
- Modify: `frontend/src/routes/-requester-access.test.tsx`

**Interfaces:**
- Consumes: `RequestsShell` from `../shell/requests-shell`.
- Produces: Route- and role-aware shell selection in `Shell` inside `__root.tsx`.

- [ ] **Step 1: Add failing integration tests in `frontend/src/routes/-requester-access.test.tsx`**

Add tests asserting:
- Admin visiting `/requests` renders `RequestsShell`: no `shell-search` command palette, no `Library`/`Settings` sidebar links, has `Discover`, `All Requests`, and `Admin` return link; clicking `Admin` returns to their start page in `AppShell` (where `shell-search` and operator nav are present).
- Admin visiting `/requests/movie/tmdb/693134` renders `RequestsShell` without `shell-search` or operator sidebar.
- Admin visiting `/calendar` still renders `AppShell` with operator nav and `shell-search`.
- Requester visiting `/requests`, `/calendar`, and `/preferences` renders `RequestsShell` (top nav with `Discover`, `My Requests`, `Calendar`, no sidebar collapse toggle, no `Admin` link).
- Requester with `requestsEnabled: false` sees `RequestsOffPage` in `RequestsShell` with no `Discover`/`My Requests`/`Calendar` nav links and working `AccountMenu`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `vp run @solarr/frontend#test -- src/routes/-requester-access.test.tsx`
Expected: FAIL on the new admin `/requests` and requester shell assertions.

- [ ] **Step 3: Update `Shell` in `frontend/src/routes/__root.tsx`**

- Compute `onRequestsRoute = location.pathname === '/requests' || location.pathname.startsWith('/requests/')`.
- Compute `useRequestsShell = signedIn !== null && (requester || (onRequestsRoute && !closed))`.
- Keep `useChangeFeed(session.kind === 'accepted' && !requester)` unchanged.
- When `useRequestsShell` is true, render `<RequestsShell>` with:
  - `key={generation}`
  - `account={signedIn.user}`
  - `activity={signedIn.requestsEnabled ? <RequestNotices /> : null}`
  - `headingInPage={requestsOff ? resolving : headingInPage || resolving}`
  - `isRequester={requester}`
  - `requestsEnabled={signedIn.requestsEnabled}`
  - `showNav={!resolving && !requestsOff && !closed}`
  - `title={requestsOff ? t('page.requests.title') : closed ? t('page.notFound.title') : title}`
- Otherwise render `<AppShell>` as before.

- [ ] **Step 4: Run tests to verify they pass**

Run: `vp run @solarr/frontend#test -- src/routes/-requester-access.test.tsx`
Expected: PASS.

---

### Task 3: Remove duplicate tab strip and fix scroll hold in `MyRequestsPage`

**Files:**
- Modify: `frontend/src/features/requests/my-requests-page.tsx`
- Modify: `frontend/src/features/requests/my-requests-page.test.tsx`

**Interfaces:**
- Consumes: `useStatePageTitle` from `../../shell/page-title`.
- Produces: Tabless `MyRequestsPage` driven by `view.tab` URL search (`discover` vs `requests`) with an `sr-only` `<h1>` and document-scroll fallback in `useHeldPlace()`.

- [ ] **Step 1: Update `frontend/src/features/requests/my-requests-page.test.tsx` for top-bar tab navigation**

- Update tests that previously clicked the inner `<Tabs>` buttons (`Discover` / `My Requests` / `All Requests`) to either render `MyRequestsPage` at `/requests?tab=requests` or assert on the URL-driven view switch directly without expecting an inner `[role="tablist"]` for Discover/Requests.
- Add a test verifying `MyRequestsPage` renders an accessible `h1` (`Discover` on discover view, `My Requests` / `All Requests` on requests view, `Requests` when `kinds` is empty) and no outer `tablist` duplicating the shell nav.
- Add/verify a test that `useHeldPlace` falls back to `window.scrollBy` when not inside a `pageScrollSelector` container.

- [ ] **Step 2: Run tests to verify they fail**

Run: `vp run @solarr/frontend#test -- src/features/requests/my-requests-page.test.tsx`
Expected: FAIL because `MyRequestsPage` still renders the inner `<Tabs>` strip.

- [ ] **Step 3: Update `frontend/src/features/requests/my-requests-page.tsx`**

- Call `useStatePageTitle(null, { inPage: true })` in `MyRequestsPage`.
- Render an `sr-only` `<h1>` inside `MyRequestsPage` / `Discovery` naming the current view (`t('requests.discover.title')` on Discover, `t('requests.all.title')` / `t('requests.list.title')` on Requests, `t('page.requests.title')` when `isDiscovering` is false).
- Remove the `<Tabs>` wrapper and the `mine` / `everyone` count queries from `Discovery`; render `{onDiscoverTab ? discoverContent : requestsContent}` directly.
- In `useHeldPlace()`, replace `place.element.closest(pageScrollSelector)?.scrollBy({ top: moved })` with:
  ```ts
  const scroller = place.element.closest(pageScrollSelector)
  if (scroller !== null) scroller.scrollBy({ top: moved })
  else globalThis.scrollBy({ top: moved })
  ```

- [ ] **Step 4: Run tests to verify they pass**

Run: `vp run @solarr/frontend#test -- src/features/requests/my-requests-page.test.tsx`
Expected: PASS.

---

### Task 4: Changelog entry, full frontend checks, and browser verification

**Files:**
- Create: `docs/changelog/requests-shell.md`

- [ ] **Step 1: Add user-facing changelog fragment**

Check `docs/changelog/README.md` for format and add `docs/changelog/requests-shell.md` describing the dedicated requesting shell for `/requests`.

- [ ] **Step 2: Run full frontend test suite and static checks**

Run:
```bash
vp run @solarr/frontend#test
vp run @solarr/frontend#check
```
Expected: All tests pass, zero type/lint/format errors.

- [ ] **Step 3: Run focused browser verification (`solarr-ui-verify`)**

Verify `/requests` in both desktop and `phone390x844` viewports against a fresh local host to confirm header layout, `--shell-bar-h` sticky alignment of `PhoneFilterBar`, zero console errors, and clean admin/requester switching.
