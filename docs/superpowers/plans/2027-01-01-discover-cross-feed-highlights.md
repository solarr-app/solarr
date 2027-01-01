# Discover Cross-Feed Highlights Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the Discover page spotlight into animated, auto-rotating cross-feed highlights showcasing 1 unique, requestable-preferred title per feed (`Trending`, `Upcoming`, `Top rated`, `Popular`) with bounded sequential loading and direct navigation to the title page.

**Architecture:** Extract pure slide selection and stability logic into `spotlight-slides.ts`, drive bounded concurrency-1 sequential fetching via `useQueries` over the existing `discoverRequestableQuery` keys in `DiscoverySpotlight`, add motion-safe CSS crossfade/slide/progress animations and WCAG 2.2.2 Pause/Play controls, and polish the `RequestTitleLink` button wrapping + test coverage from the already-applied spotlight navigation fix.

**Tech Stack:** React 19, TypeScript, TanStack Query, TanStack Router, Tailwind CSS v4, Lingui i18n, Vitest + Testing Library + axe-core, Playwright.

**Spec:** `docs/superpowers/specs/2027-01-01-discover-cross-feed-highlights-design.md`

## Global Constraints

- Frontend-only: reuse existing `/api/v1/requests/discover` via `discoverRequestableQuery(kinds, feed, 1, scope)` with zero backend, OpenAPI, SDK, or CLI changes.
- Bounded concurrency: fetch at most 1 background spotlight feed at a time after the active feed settles (metadata provider pool limit is 4 in `src/solarr/plugins/runtime.py`; 5th concurrent call fails immediately with `PluginUnavailable`).
- Zero extra background feed calls for search-only kinds (`items.length === 0 && unsupportedKinds.length > 0 && unavailableKinds.length === 0`).
- Plain-text feed eyebrow (`Trending`, `Upcoming`, `Top rated`, `Popular`) aligned on one baseline row with `TitleStateBadge`; reserve pill/badge styling for operational status (`DESIGN.md:264`).
- Respect both `@media (prefers-reduced-motion: reduce)` and `:root[data-motion='reduced']`: motion resolves to `0ms` and auto-rotation is disabled under reduced motion.
- WCAG 2.2.2 / WAI carousel: Pause/Play button first in keyboard order inside the turner pill and always visible wherever the spotlight renders; pause on hover, focus-within, hidden tab, or explicit Pause; persistent `sr-only` `aria-live="polite"` region announces manual turns only.
- User-facing changes add a standalone note in `docs/changelog/`; never edit `CHANGELOG.md`.

## Review Focus

1. **Slow active feed & partial feed failure:** Background feeds stay disabled while the active feed is pending, and if one feed errors (503) while others succeed, the spotlight still renders the successful feeds' slides. (Covered in Task 3.)
2. **Media-kind tab switch mid-warmup:** Switching from Movies to TV remounts `DiscoverySpotlight` (`key={kindsKey}`), resetting `activeKey`, `userPaused`, and announcement state so no stale slide leaks across kinds. (Covered in Task 3.)
3. **Tiny / overlapping catalog (Audible or 1-title fixture):** When all 4 feeds return the same title, deduplication produces 1 slide, turner controls are omitted, and auto-rotation does not run. (Covered in Tasks 2 & 3.)
4. **Active slide removed by `Hide available`:** When toggling `Hide available` filters out the currently viewed slide, selection falls back deterministically to the clamped index (or hides the spotlight cleanly when 0 slides remain). (Covered in Tasks 2 & 3.)
5. **Feed-pill cache reuse after warmup:** Clicking `Popular` after spotlight warmup renders from TanStack Query's cache without sending a second `feed=popular&page=1` request. (Covered in Task 3.)

---

### Task 1: Nav-link polish, Pause icon, spotlight motion keyframes & i18n keys

**Files:**
- Modify: `frontend/src/features/requests/request-cells.tsx:7-10`
- Modify: `frontend/src/ui/icon.tsx`
- Modify: `frontend/src/design/tokens.css`
- Modify: `frontend/src/i18n/message-manifest.ts`
- Update generated catalogs: `frontend/src/i18n/catalogs/` (via `i18n:extract` & `i18n:compile`)
- Test: `frontend/src/design/tokens.test.ts`

**Interfaces:**
- Produces:
  - `IconName` union includes `'pause'` in `frontend/src/ui/icon.tsx`.
  - CSS keyframes/utilities in `frontend/src/design/tokens.css`: `solarr-spotlight-enter-next`, `solarr-spotlight-enter-prev`, `solarr-spotlight-fade`, `solarr-spotlight-progress` (all suppressed under reduced motion).
  - i18n message keys in `frontend/src/i18n/message-manifest.ts`:
    - `'requests.spotlight.pause'` (`'Pause spotlight rotation'`)
    - `'requests.spotlight.play'` (`'Resume spotlight rotation'`)
    - `'requests.spotlight.announced'` (`'{feed}: {title}'`)
  - `primaryLinkClass` / `secondaryLinkClass` in `frontend/src/features/requests/request-cells.tsx` include `whitespace-normal break-normal`.

- [ ] **Step 1: Add a failing test in `frontend/src/design/tokens.test.ts`**

Add an assertion verifying `tokens.css` defines the spotlight keyframes (`solarr-spotlight-enter-next`, `solarr-spotlight-enter-prev`, `solarr-spotlight-fade`, `solarr-spotlight-progress`) and disables spotlight animation under reduced motion.

- [ ] **Step 2: Run the token test to verify it fails**

Run: `./node_modules/.bin/vp -C frontend test run src/design/tokens.test.ts`
Expected: FAIL because the spotlight keyframes are not defined in `tokens.css` yet.

- [ ] **Step 3: Implement the four small primitives**

1. In `frontend/src/features/requests/request-cells.tsx`, add `whitespace-normal break-normal` to `linkButtonClass` so button-styled links wrap between words like `Button`.
2. In `frontend/src/ui/icon.tsx`, add `'pause'` to `IconName` and `pause: 'M8.5 6v12M15.5 6v12'` to `paths`.
3. In `frontend/src/design/tokens.css`:
   - Define keyframes inside `@theme`:
     - `solarr-spotlight-enter-next` (from `opacity: 0; translate: 12px 0` to `opacity: 1; translate: 0 0`)
     - `solarr-spotlight-enter-prev` (from `opacity: 0; translate: -12px 0` to `opacity: 1; translate: 0 0`)
     - `solarr-spotlight-fade` (from `opacity: 0` to `opacity: 1`)
     - `solarr-spotlight-progress` (from `scale: 0 1` to `scale: 1 1` with `transform-origin: start`)
   - Ensure `:root[data-motion='reduced']` and `@media (prefers-reduced-motion: reduce)` resolve duration tokens to `0ms` (already present) and disable `[data-spotlight-progress]` / spotlight enter animations cleanly.
4. In `frontend/src/i18n/message-manifest.ts`, add `requests.spotlight.pause`, `requests.spotlight.play`, and `requests.spotlight.announced`, then run `pnpm --dir frontend run i18n:extract && pnpm --dir frontend run i18n:compile`.

- [ ] **Step 4: Run tests and check**

Run: `./node_modules/.bin/vp -C frontend test run src/design/tokens.test.ts && ./node_modules/.bin/vp -C frontend check`
Expected: PASS (all token tests green, zero lint/type/format warnings).

---

### Task 2: Pure cross-feed selector & slide stability helpers (`spotlight-slides.ts`)

**Files:**
- Create: `frontend/src/features/requests/spotlight-slides.ts`
- Create: `frontend/src/features/requests/spotlight-slides.test.ts`

**Interfaces:**
- Consumes: `DiscoveryFeed`, `RequestCandidate` from `../../api/reads`; `isAvailable` from `./candidate-grid`; `candidateKey` from `./use-discovery-feed`.
- Produces (exported from `frontend/src/features/requests/spotlight-slides.ts`):
  - `SPOTLIGHT_FEEDS: readonly DiscoveryFeed[] = ['trending', 'upcoming', 'top_rated', 'popular']`
  - `type SpotlightSlide = Readonly<{ candidate: RequestCandidate; feed: DiscoveryFeed; key: string }>`
  - `orderedSpotlightFeeds(activeFeed: DiscoveryFeed): readonly DiscoveryFeed[]`
  - `selectSpotlightSlides(byFeed: Readonly<Partial<Record<DiscoveryFeed, readonly RequestCandidate[]>>>, hideAvailable: boolean): readonly SpotlightSlide[]`
  - `resolveActiveSlideIndex(slides: readonly SpotlightSlide[], activeKey: string | null, fallbackIndex: number): number`

- [ ] **Step 1: Write failing unit tests in `frontend/src/features/requests/spotlight-slides.test.ts`**

Test cases:
1. `orderedSpotlightFeeds` puts `activeFeed` first followed by remaining feeds in `SPOTLIGHT_FEEDS` order (e.g., `'popular'` -> `['popular', 'trending', 'upcoming', 'top_rated']`; `'trending'` -> `['trending', 'upcoming', 'top_rated', 'popular']`).
2. `selectSpotlightSlides` picks 1 title per feed in canonical `SPOTLIGHT_FEEDS` order (`trending`, `upcoming`, `top_rated`, `popular`), even when `byFeed` keys were populated in a different order.
3. Preference tiers within each feed (preserving feed rank within a tier):
   - Prefers unowned & unrequested with backdrop over available or requested titles.
   - Falls back in exact order: unowned+unrequested (no backdrop) -> unowned+requested (with backdrop) -> unowned+requested (no backdrop) -> available (with backdrop) -> available (no backdrop).
4. `hideAvailable: true` excludes available titles completely (falls back to empty for a feed whose only titles are available).
5. Deduplication across feeds: if title `A` tops both `trending` and `popular` (and/or all 4 feeds contain only `A`), `trending` claims `A`, `popular` advances to its next unique candidate `B`, and an all-identical single-title catalog yields exactly 1 slide.
6. `resolveActiveSlideIndex`:
   - Returns `0` when `activeKey` is `null` or `slides` is empty.
   - Preserves the index of `activeKey` when an earlier feed resolves and shifts that title to a different slot.
   - Falls back to `Math.min(fallbackIndex, slides.length - 1)` when `activeKey` disappears (e.g., after toggling `hideAvailable`).

- [ ] **Step 2: Run the new test file to verify it fails**

Run: `./node_modules/.bin/vp -C frontend test run src/features/requests/spotlight-slides.test.ts`
Expected: FAIL because `spotlight-slides.ts` does not exist yet.

- [ ] **Step 3: Implement `frontend/src/features/requests/spotlight-slides.ts`**

Implement `SPOTLIGHT_FEEDS`, `SpotlightSlide`, `orderedSpotlightFeeds`, `selectSpotlightSlides`, and `resolveActiveSlideIndex` as pure functions matching the exact 6 preference tiers and deduplication order in the spec.

- [ ] **Step 4: Run the test file and `vp check` to verify it passes**

Run: `./node_modules/.bin/vp -C frontend test run src/features/requests/spotlight-slides.test.ts && ./node_modules/.bin/vp -C frontend check`
Expected: PASS (all tests green, zero warnings/errors).

---

### Task 3: Cross-feed `DiscoverySpotlight` with sequential loading, animation & auto-rotation

**Files:**
- Modify: `frontend/src/features/requests/discovery-spotlight.tsx`
- Modify: `frontend/src/features/requests/my-requests-page.tsx:186-195`
- Modify: `frontend/src/features/requests/my-requests-page.test.tsx`

**Interfaces:**
- Consumes:
  - `SPOTLIGHT_FEEDS`, `SpotlightSlide`, `orderedSpotlightFeeds`, `resolveActiveSlideIndex`, `selectSpotlightSlides` from `./spotlight-slides`.
  - `feedLabelKeys` from `./discovery-feed`.
  - `reducedMotionQuery` from `../../design/appearance` and `useMediaQuery` from `../../design/use-media-query`.
  - `primaryLinkClass`, `Rating`, `RequestTitleLink` from `./request-cells`.
  - `Icon` (`'pause'`, `'play'`, `'chevron'`) from `../../ui`.
- Produces:
  - Updated `DiscoverySpotlight` signature:
    ```ts
    export function DiscoverySpotlight({
      activeFeed,
      from,
      hideAvailable,
      kinds,
      scope,
    }: Readonly<{
      activeFeed: DiscoveryFeed
      from: RequestsSearch
      hideAvailable: boolean
      kinds: readonly string[]
      scope?: string
    }>)
    ```

- [ ] **Step 1: Update & add failing tests in `frontend/src/features/requests/my-requests-page.test.tsx`**

1. **Strengthen the spotlight nav test** (from Codex's nav review):
   - Return a valid title payload (not 404) from `title`, activate the link, verify no QuickInspect dialog (`role="dialog"`) opens, verify title page renders, and verify returning preserves `kind=movie`, `feed=popular`, and `hideAvailable=true`.
2. **Update existing spotlight/discover tests** whose assertions depended on 1-feed / 5-slide trending behavior (around lines 406, 434, 581, 707, 983):
   - Assert per-feed/page calls cleanly rather than a single global count of 1 where sequential warmup legitimately runs, and verify that switching to `Popular` after warmup reuses cache without issuing a duplicate `feed=popular&page=1` call.
3. **Add targeted behavioral tests for cross-feed highlights:**
   - **Cross-feed slides & eyebrow labels:** serves distinct titles per feed (`Trending`, `Upcoming`, `Top rated`, `Popular`), verifies 4 dots, plain-text feed eyebrow for each slide, preference for unowned/unrequested titles, and zero extra title-detail requests (`/api/v1/requests/titles/` excluding artwork URLs) while turning slides.
   - **Bounded sequential loading & search-only guard:** uses deferred promises per feed to verify at most 1 spotlight discover request is in flight at a time (starting with `activeFeed`), that partial failure (e.g. `upcoming` returns 503) still renders the other 3 slides, and that a search-only active feed (`items: []`, `unsupported_kinds: ['audiobook']`) triggers 0 background feed calls.
   - **Progressive stability & `Hide available` fallback:** starts on `popular` (`[A, B]`), then resolves `trending` (`[A, C]`) and verifies slide `A` stays displayed (updating its label to `Trending` without jumping to `C`); toggling `Hide available` when the active slide is available falls back cleanly, and when all feeds have only available titles it hides cleanly (`null`).
   - **Single-slide catalog:** when all 4 feeds return the same title, only 1 slide renders and Pause/Play, arrows, and dots are omitted.
   - **Auto-rotation, pause rules & live region:** with fake timers, verifies slide advances after `8_000` ms while keeping the `sr-only` polite live region empty; verifies rotation pauses on Pause button (first focusable control in turner pill), hover (`pointerEnter`), focus inside spotlight (`focus`), `document.visibilityState === 'hidden'`, and `setMedia({ [reducedMotionQuery]: true })`; verifies manual Next/Previous updates the polite live region and resets the 8s countdown; verifies axe accessibility passes (`expectNoAccessibilityViolations`).

- [ ] **Step 2: Run `my-requests-page.test.tsx` to verify the new tests fail**

Run: `./node_modules/.bin/vp -C frontend test run src/features/requests/my-requests-page.test.tsx`
Expected: FAIL on the new cross-feed, sequential-loading, and auto-rotation assertions.

- [ ] **Step 3: Implement cross-feed `DiscoverySpotlight` and wire `activeFeed` in `my-requests-page.tsx`**

In `frontend/src/features/requests/discovery-spotlight.tsx`:
1. Fetch page 1 of `orderedSpotlightFeeds(activeFeed)` via `useQueries` with `enabled` chained sequentially:
   - `index === 0`: always `true`.
   - `index > 0`: `!activeIsSearchOnly && previousResults[index - 1]` has settled (`!isPending`).
   - Build `byFeed` from resolved `data?.items` and call `selectSpotlightSlides(byFeed, hideAvailable)`.
2. State & stability:
   - Track `activeKey: string | null`, `fallbackIndex: number`, `direction: 'next' | 'prev'`, `resetNonce: number`, `announcement: string`, `userPaused: boolean`, `hovered: boolean`, `focused: boolean`, `pageHidden: boolean`.
   - Resolve `index = resolveActiveSlideIndex(slides, activeKey, fallbackIndex)` and `slide = slides[index]`.
   - While `slides.length === 0 && anyPending`, return `<div aria-hidden="true" className={frameClass} />`; if `slide === undefined`, return `null`.
3. Auto-rotation:
   - `const reducedMotion = useMediaQuery(reducedMotionQuery)`
   - `const isRotating = slides.length >= 2 && !userPaused && !hovered && !focused && !pageHidden && !reducedMotion`
   - `useEffect` schedules `setTimeout` for `8_000` ms when `isRotating`, advancing `(index + 1) % slides.length` with `direction = 'next'` and leaving `announcement` untouched.
   - Manual `turn(by)` / `choose(pos)` sets `activeKey`, `fallbackIndex`, `direction`, increments `resetNonce`, and updates `announcement = t('requests.spotlight.announced', { feed: t(feedLabelKeys[next.feed]), title: next.candidate.title })`.
4. Presentation & animation:
   - `SpotlightArt` keeps the previous backdrop URL underneath while the new backdrop fades in (`solarr-spotlight-fade`), maintaining the full readability wash so bright artwork never reduces text contrast.
   - Content block (`poster` + text) animates via `motion-safe:animate-[solarr-spotlight-enter-next_...]` / `prev` keyed on `slide.key` (skipped on initial mount so first paint doesn't slide sideways).
   - Eyebrow row: plain subordinate text `t(feedLabelKeys[slide.feed])` (`text-label font-medium uppercase tracking-wide text-fg-secondary`) on a `flex flex-wrap items-baseline gap-2` row with `<TitleStateBadge>`.
   - `SpotlightTurner`: Pause/Play button **first** in DOM/keyboard order (always visible, toggling `'pause'`/`'play'` icon + `aria-label` + `aria-pressed`), Previous chevron, slide dots (active pill shows a `motion-safe` progress fill bar running for `8s` when `isRotating`, hidden/paused otherwise), Next chevron.
   - Persistent `<p aria-live="polite" className="sr-only">{announcement}</p>` outside the animated container.
   - In `frontend/src/features/requests/my-requests-page.tsx`, pass `activeFeed={view.feed}` to `<DiscoverySpotlight>`.

- [ ] **Step 4: Run tests and `vp check`**

Run: `./node_modules/.bin/vp -C frontend test run src/features/requests/my-requests-page.test.tsx src/features/requests/spotlight-slides.test.ts src/features/requests/quick-inspect.test.tsx && ./node_modules/.bin/vp -C frontend check`
Expected: PASS (all tests green, zero lint/type/format errors).

---

### Task 4: Changelog entry, full frontend checks & real-browser visual verification

**Files:**
- Create: `docs/changelog/discover-cross-feed-highlights.md`

- [ ] **Step 1: Add the changelog entry**

Read `docs/changelog/README.md` (or an existing changelog entry such as `docs/changelog/discover-media-kind-tabs.md`) to match exact format, then create `docs/changelog/discover-cross-feed-highlights.md` summarizing direct spotlight navigation, cross-feed highlights, and pauseable auto-rotation.

- [ ] **Step 2: Run full frontend checks, tests, and production build**

Run: `./node_modules/.bin/vp -C frontend check && ./node_modules/.bin/vp -C frontend test run && ./node_modules/.bin/vp -C frontend build`
Expected: PASS (all workspace checks, unit tests, and build succeed).

- [ ] **Step 3: Real-browser visual & layout-stability verification**

Follow `.agents/skills/solarr-ui-verify/SKILL.md` (`tools/ui_verify.py` / Playwright against the fresh build) at tablet (`768x1024`) and desktop (`1280x800` / `1440x900`) viewports, including dark/light themes and long titles:
- Verify the spotlight shows the plain-text feed eyebrow (`Trending`, `Upcoming`, `Top rated`, `Popular`), `View details` navigates straight to `/requests/$kind/$namespace/$value` without opening QuickInspect, and Back returns to Discover.
- Measure the Y coordinate of the filter row / poster grid across every slide turn to verify zero vertical layout shift.
- Verify keyboard focus order puts Pause/Play first in the turner pill, hover/focus pauses auto-rotation, and reduced motion disables animation/auto-rotation.
- Visually inspect captured screenshots via `read_file` before reporting completion.
