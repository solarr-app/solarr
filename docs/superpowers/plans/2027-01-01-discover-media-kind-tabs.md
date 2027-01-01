# Discover Media-Type Tabs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Discover's multi-select media-type filter popover and "All" option with a single-select, full-width underline section tab bar (Option A) at the top of Discover, and decouple `My Requests` / `All Requests` to keep an "All" single-select filter.

**Architecture:** `useRequestsView` narrows from multi-kind arrays to a single active `kind` while staying backward-compatible with legacy `?kind=all`, `?kind=movie,series`, and multi-kind `pageViews.requests.kinds` preferences. Discover renders a full-width underline `KindTabs` bar (with media-kind icons and desktop right-aligned `WeeklyQuota`) above `RequestSearch` on both desktop and mobile, turning mobile's `Hide available` into a direct toggle button. `FilteredRequests` in `my-requests-panel.tsx` switches to a simple single-select filter with `"All"`, allowing removal of the multi-select `KindFilter` popover.

**Tech Stack:** React 19, TypeScript, TanStack Router, TanStack Query, React Aria Components, Tailwind CSS v4 (Solarr semantic tokens), Lingui i18n, Vitest, Testing Library, Playwright (`tools/ui_verify.py`).

**Spec:** [2027-01-01-discover-media-kind-tabs-design.md](file:///home/nico/.t3/worktrees/solarr-app/t3-a4b1cc2b-78cc2152ac28801e/docs/superpowers/specs/2027-01-01-discover-media-kind-tabs-design.md)

## Global Constraints

- Single-select only on Discover; no multi-select and no `"All"` option.
- Top-level Requests shell navigation (`Discover`, `My Requests` / `All Requests`, `Calendar`) stays unchanged.
- Media-type tabs are always visible on desktop and mobile when 2+ media types are allowed; hidden when only 1 media type is allowed.
- Legacy URLs (`?kind=all`, `?kind=movie,series`) and saved `pageViews.requests.kinds` arrays resolve cleanly to one valid allowed kind with no backend schema changes.
- Switching media types while a search query is active preserves the query and re-runs it in the newly selected media type.
- Use Solarr semantic tokens (`frontend/src/design/tokens.css`), React Aria accessibility primitives, and Lingui message catalog keys (no raw palette colors or untranslated strings).
- Run `vp run @solarr/frontend#test` and `vp run @solarr/frontend#check` from repo root (never bare `vp test run`).

## Review Focus

1. **Legacy URLs and multi-kind preferences:** Opening `?kind=all`, `?kind=movie,series`, `?kind=bogus`, or having saved `kinds: ['movie', 'series']` resolves cleanly to the first valid allowed kind with that tab selected.
2. **Search query persistence across tab switches:** Submitting a search on Movies and switching to TV keeps the query in the input/URL and fetches TV search results without flashing stale Movie results.
3. **Not-set-up first kind default:** When Movies is allowed but `setUp: false` and TV is allowed with `setUp: true`, landing on `/requests` with no URL or saved preference defaults to TV rather than a dead-end notice.
4. **Single allowed media type:** When only one media type is allowed, the tab bar is omitted, `WeeklyQuota` still renders, and mobile `Hide available` still toggles cleanly.
5. **Narrow phone layout (`390x844`) with 3 kinds:** Tabs fit cleanly above the sticky search + direct `Hide available` toggle without horizontal overflow, text clipping, or broken sticky offsets.

---

### Task 1: Single-Kind Resolution & `useRequestsView`

**Files:**
- Modify: `frontend/src/features/requests/use-requests-view.ts`
- Modify: `frontend/src/routing/state.ts:163-171`
- Test: `frontend/src/features/requests/use-requests-view.test.ts` (create)

**Interfaces:**
- Produces:
  - `resolveActiveKind(askedKind: string | undefined, savedKinds: readonly string[] | null | undefined, allowed: readonly RemainingRequests[]): string`
  - `RequestsView` with `kind: string`, `apiKinds: readonly [string]`, `selectKind: (kind: string) => void` (removing `isAll`, `kinds`, `selectAllKinds`, `toggleKind`).

- [ ] **Step 1: Write failing unit tests for `resolveActiveKind`**

Create `frontend/src/features/requests/use-requests-view.test.ts` testing:
1. Valid single `askedKind` (`'series'`) returns `'series'`.
2. Legacy comma-separated `askedKind` (`'series,movie'`) returns first valid allowed kind (`'series'`).
3. Legacy `askedKind: 'all'` or unknown `'podcast'` falls through to `savedKinds`, then defaults.
4. Legacy multi-kind `savedKinds: ['audiobook', 'series']` returns first valid allowed kind (`'audiobook'`).
5. When `askedKind` and `savedKinds` are absent and the first allowed kind has `setUp: false` while the second has `setUp: true`, returns the first set-up kind (`'series'`).
6. When none are set up, returns the first allowed kind (`'movie'`).

- [ ] **Step 2: Run test to verify it fails**

Run: `vp run @solarr/frontend#test -- src/features/requests/use-requests-view.test.ts`
Expected: FAIL (`resolveActiveKind` is not exported).

- [ ] **Step 3: Implement `resolveActiveKind` and update `useRequestsView`**

In `frontend/src/features/requests/use-requests-view.ts`:
- Export `resolveActiveKind(askedKind, savedKinds, allowed)` implementing the exact 3-step fallback:
  1. First entry in `askedKind.split(',')` (ignoring `'all'` and empty segments) present in `allowedKinds`.
  2. First entry in `savedKinds` present in `allowedKinds`.
  3. First entry in `allowed` with `entry.setUp === true`, else `allowed[0].kind`.
- Update `RequestsView` to expose `kind: string`, `apiKinds: readonly [string]` (`[kind]`), `scopeKey` (empty when active kind is not set up, else `kind`), and `selectKind: (next: string) => void` which saves `remember({ kinds: [next] }, ['kinds'])` and navigates with `show({ kind: next })` (keeping `query`, `feed`, `hideAvailable`).
- Update the JSDoc comment on `RequestsSearch.kind` in `frontend/src/routing/state.ts`.

- [ ] **Step 4: Run test to verify it passes**

Run: `vp run @solarr/frontend#test -- src/features/requests/use-requests-view.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/features/requests/use-requests-view.ts frontend/src/features/requests/use-requests-view.test.ts frontend/src/routing/state.ts
git commit -m "feat(requests): switch useRequestsView to single active media kind"
```

---

### Task 2: Media-Kind Icons, i18n Copy, and Discover Controls (Option A)

**Files:**
- Modify: `frontend/src/ui/icon.tsx`
- Modify: `frontend/src/i18n/message-manifest.ts`
- Modify: `frontend/src/i18n/catalogs/en/messages.po` (via `i18n:extract` / `i18n:compile`)
- Modify: `frontend/src/i18n/catalogs/en-XA/messages.po` (via `i18n:extract` / `i18n:compile`)
- Modify: `frontend/src/features/requests/request-status.tsx`
- Modify: `frontend/src/features/requests/discovery-controls.tsx`

**Interfaces:**
- Consumes: `RequestsView` (`kind`, `selectKind`, `hideAvailable`, `query`, `show`) from Task 1.
- Produces:
  - `IconName` additions: `'movie' | 'tv' | 'audiobook'` in `frontend/src/ui/icon.tsx`.
  - `requestKindSearchPlaceholder(t: Translate, kind: string): string` in `frontend/src/features/requests/request-status.tsx`.
  - `KindTabs({ allowed, quota, view }: { allowed: readonly RemainingRequests[]; quota?: ReactNode; view: RequestsView })` in `frontend/src/features/requests/discovery-controls.tsx` — full-width underline React Aria `Tabs` (`TabList` + `Tab`, `aria-label={t('requests.kind.label')}`) with media-kind icons, optional right-aligned `quota` on desktop, returning `null` when `allowed.length < 2`.
  - `WeeklyQuota({ entry, className }: { entry: RemainingRequests | undefined; className?: string })` — single-line quota for the active media type.
  - `RequestSearch` — uses `requestKindSearchPlaceholder(t, view.kind)` as placeholder.
  - `DiscoveryBar` — sticky mobile row with `RequestSearch` and a direct `HideAvailable` toggle button (no bottom sheet when only `Hide available` exists).

- [ ] **Step 1: Add `'movie'`, `'tv'`, and `'audiobook'` icons to `frontend/src/ui/icon.tsx`**

Add clean single-path 24x24 stroke icons matching the existing `1.75` stroke weight style in `paths`.

- [ ] **Step 2: Add per-kind search placeholder i18n keys and compile catalogs**

In `frontend/src/i18n/message-manifest.ts`, add:
- `'requests.search.placeholder.movie'`: `"Search movies…"`
- `'requests.search.placeholder.series'`: `"Search TV shows…"`
- `'requests.search.placeholder.audiobook'`: `"Search audiobooks…"`

Add `requestKindSearchPlaceholder(t, kind)` in `frontend/src/features/requests/request-status.tsx` falling back to `t('requests.search.placeholder')` for unknown kinds.

Run: `pnpm --filter @solarr/frontend i18n:extract && pnpm --filter @solarr/frontend i18n:compile`
Expected: Catalogs updated with zero missing-key errors.

- [ ] **Step 3: Implement `KindTabs`, simplified `WeeklyQuota`, kind-aware `RequestSearch`, and direct-toggle `DiscoveryBar`**

In `frontend/src/features/requests/discovery-controls.tsx`:
- Keep `KindFilter` temporarily exported until Task 4 decouples `my-requests-panel.tsx` (so typecheck stays green after every task).
- Add `KindTabs` using React Aria `Tabs` / `TabList` / `Tab` styled as Solarr's underline section tabs (`border-b border-border`, active `border-accent font-semibold text-accent`, `gap-2` with `<Icon className="size-4 shrink-0" name={kindIcon(entry.kind)} />`), with right-aligned `quota` slot when provided, and equal-width/scrollable tabs on mobile.
- Simplify `WeeklyQuota` to render `remainingLabel(t, entry)` when `entry?.setUp` is true (keeping `data-testid="requests-quota"`).
- Update `RequestSearch` placeholder to `requestKindSearchPlaceholder(t, view.kind)`.
- Update `DiscoveryBar` on mobile to render a sticky row (`data-testid="discovery-bar"`) containing `RequestSearch` + a direct toggle `Button` (`isSelected={view.hideAvailable}`, `aria-label={t('requests.feed.hideAvailable')}`) instead of `PhoneFilterBar` + `BottomSheet`.

- [ ] **Step 4: Run typecheck to verify clean compilation**

Run: `vp run @solarr/frontend#check`
Expected: Only expected call-site mismatches in `my-requests-page.tsx` (fixed in Task 3), zero errors in `icon.tsx`, `i18n`, `request-status.tsx`, or `discovery-controls.tsx`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/ui/icon.tsx frontend/src/i18n/ frontend/src/features/requests/request-status.tsx frontend/src/features/requests/discovery-controls.tsx
git commit -m "feat(requests): add Option A KindTabs and kind-aware discovery controls"
```

---

### Task 3: Wire Option A into `MyRequestsPage` and Update Discover Tests

**Files:**
- Modify: `frontend/src/features/requests/my-requests-page.tsx`
- Modify: `frontend/src/features/requests/my-requests-page.test.tsx`

**Interfaces:**
- Consumes: `useRequestsView` (`kind`, `apiKinds`, `selectKind`) from Task 1; `KindTabs`, `WeeklyQuota`, `RequestSearch`, `DiscoveryBar` from Task 2.

- [ ] **Step 1: Update `MyRequestsPage` (`Discovery`) to render Option A**

In `frontend/src/features/requests/my-requests-page.tsx`:
- Compute `activeEntry = allowed.find((entry) => entry.kind === view.kind)` and `canBrowse = activeEntry?.setUp === true`.
- Desktop layout:
  - When `allowed.length > 1`, render `<KindTabs allowed={allowed} quota={<WeeklyQuota entry={activeEntry} />} view={view} />` at the top of Discover.
  - When `allowed.length === 1`, render `<WeeklyQuota entry={activeEntry} />` above search.
  - Directly below, render `<RequestSearch ... withButton />` when `canBrowse`.
  - Remove `WeeklyQuota` from `FilterTail` (since desktop now shows it on the `KindTabs` rule, or above search for single-kind).
- Mobile layout:
  - Render `<WeeklyQuota entry={activeEntry} />`, then `<KindTabs allowed={allowed} view={view} />`, then `<DiscoveryBar ... />` (when `canBrowse`).
- When `!canBrowse` (active kind is not set up), render `notSetUpMessage(t, view.kind)` and `<WholeList />` cleanly below the tabs so the user can still switch to another allowed media type.

- [ ] **Step 2: Update `frontend/src/features/requests/my-requests-page.test.tsx` for Option A and Review Focus cases**

Update existing kind-filter tests to interact with `role="tab"` (`Movies`, `TV`, `Audiobooks`) instead of `openKindFilter()`, and ensure tests cover:
1. Switching tabs updates URL (`?kind=series`, `?kind=audiobook`), updates `requests-quota` to the active kind's single line, updates search placeholder (`Search movies…` / `Search TV shows…` / `Search audiobooks…`), and remembers `[kind]`.
2. Legacy `?kind=all` and `?kind=movie,series` resolve to a single active tab (`Movies`) without error.
3. Switching tabs while a search query is active preserves the query and re-fetches search results for the new kind.
4. When Movies has `setUp: false` and TV has `setUp: true`, initial load defaults to TV; clicking Movies shows the Movies not-set-up message while keeping tabs interactive.
5. Single allowed media type omits the tablist, still shows `WeeklyQuota`, and allows mobile `Hide available` toggling.
6. Mobile (`narrowDataQuery`) renders visible `KindTabs` above `discovery-bar` and toggles `Hide available` directly without opening a bottom sheet.

- [ ] **Step 3: Run tests and typecheck**

Run: `vp run @solarr/frontend#test -- src/features/requests/my-requests-page.test.tsx`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/features/requests/my-requests-page.tsx frontend/src/features/requests/my-requests-page.test.tsx
git commit -m "feat(requests): use Option A KindTabs on Discover"
```

---

### Task 4: Decouple `My Requests` / `All Requests` Filter and Remove Multi-Select `KindFilter`

**Files:**
- Modify: `frontend/src/features/requests/my-requests-panel.tsx`
- Modify: `frontend/src/features/requests/discovery-controls.tsx` (remove unused `KindFilter` and `KindSwitch`)
- Modify: `frontend/src/features/requests/all-requests-page.test.tsx` (update if it asserts on multi-select checkboxes)

**Interfaces:**
- Removes: `KindFilter` and `KindSwitch` from `frontend/src/features/requests/discovery-controls.tsx`.

- [ ] **Step 1: Replace multi-select `selectedKinds` in `FilteredRequests` (`my-requests-panel.tsx`) with single-select `selectedKind: string` (`'all'` default)**

In `frontend/src/features/requests/my-requests-panel.tsx`:
- Replace `selectedKinds: readonly string[]` with `selectedKind: string` (`'all'` default).
- When `kinds.length > 1`:
  - Desktop: render `<Select label={t('requests.kind.label')} labelHidden ... />` with `{ id: 'all', label: kindChoiceLabel(t, 'all') }` plus each kind.
  - Mobile (`PhoneFilterBar`): render `<RadioGroup label={t('requests.kind.label')} ... />` inside the sheet (keeping `"All"` + each kind), with `PhoneFilterBar`'s `kind` label showing `kindChoiceLabel(t, selectedKind)`.
- Remove `KindFilter` and `KindSwitch` from `frontend/src/features/requests/discovery-controls.tsx`.

- [ ] **Step 2: Run all requests tests and typecheck**

Run: `vp run @solarr/frontend#test -- src/features/requests/` and `vp run @solarr/frontend#check`
Expected: All requests tests PASS, zero type/lint errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/features/requests/my-requests-panel.tsx frontend/src/features/requests/discovery-controls.tsx frontend/src/features/requests/all-requests-page.test.tsx
git commit -m "refactor(requests): simplify requests list media filter to single-select"
```

---

### Task 5: Changelog, Full Frontend Suite & Browser Verification

**Files:**
- Create: `docs/changelog/discover-media-kind-tabs.md` (check `docs/changelog/README.md` for exact format)

- [ ] **Step 1: Add user-facing changelog entry**

Read `docs/changelog/README.md` and create `docs/changelog/discover-media-kind-tabs.md` describing the new single-select Discover media-type tabs.

- [ ] **Step 2: Run full frontend checks and tests**

Run: `vp run @solarr/frontend#check && vp run @solarr/frontend#test`
Expected: All checks and tests PASS.

- [ ] **Step 3: Browser-verify Discover at desktop and phone (`390x844`) viewports**

Run focused browser verification against a fresh synthetic local host (`uv run python tools/ui_verify.py` or equivalent per `docs/ui-verification.md`) on `/requests` at both desktop and `phone390x844` viewports, inspecting screenshots to verify:
- Movies / TV / Audiobooks underline tabs align cleanly with icons and right-aligned quota on desktop.
- Mobile (`390x844`) shows all 3 tabs cleanly without overflow, with sticky search + direct `Hide available` toggle underneath.
- Switching to Audiobooks renders the search-only state cleanly with no orphaned Spotlight or feed pills.
- Light and dark themes both have clear contrast and active underline visibility.

- [ ] **Step 4: Commit**

```bash
git add docs/changelog/discover-media-kind-tabs.md
git commit -m "docs(changelog): note Discover single-select media-type tabs"
```
