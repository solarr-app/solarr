# Frontend PWA Installability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Solarr web frontend installable as a standalone PWA across desktop and mobile browsers without adding a service worker or client-side caching.

**Architecture:** Ship a static `manifest.webmanifest` with relative URLs and four PNG icons rendered from `favicon.svg` in `frontend/public/`, wire manifest/icon/theme-color metadata in `frontend/src/routes/__root.tsx`, keep `<meta name="theme-color">` synchronized with Solarr's light/dark/high-contrast theme in `frontend/src/design/appearance.ts`, and configure FastAPI to serve `.webmanifest` as `application/manifest+json` with `Cache-Control: no-cache`.

**Tech Stack:** TanStack Start / React 19 / Vite+ (`vp`), Vitest, FastAPI / Starlette, pytest, `rsvg-convert` (build-time icon generation only).

**Spec:** `docs/superpowers/specs/2026-12-31-frontend-pwa-installability-design.md`

## Global Constraints

- No service worker and no client-side caching layer.
- Strict same-origin CSP in `src/solarr/api/http/frontend_cache.py` (`default-src 'self'`, hashed inline scripts only) must remain intact.
- Works identically at `/` and under any `SOLARR_WEB_BASE_PATH` sub-path deployment.
- No new runtime dependencies in Python or frontend `package.json`.
- Theme colors match Solarr surface tokens verbatim: light `#fafafa`, dark `#09090b`, high-contrast `#ffffff`.
- Manifest fields: `name: "Solarr"`, `short_name: "Solarr"`, `display: "standalone"`, `start_url: "./"`, `scope: "./"`, `background_color: "#09090b"`, `theme_color: "#09090b"`.

## Review Focus

- Missing `.webmanifest` MIME mapping in minimal Linux/container `/etc/mime.types`: host must still return `application/manifest+json` (pinned in Task 3).
- Sub-path deployment (`SOLARR_WEB_BASE_PATH=/solarr`): manifest uses relative `./` URLs and `__root.tsx` prefixes `<link>` hrefs with `deploymentBasePath()` (pinned in Tasks 1 and 2).
- `appearanceBootstrap` serialized without module scope: `themeColors` must be passed as a serialized argument, never closed over from module scope, and tested in `vm.runInNewContext` (pinned in Task 2).
- Absent `<meta name="theme-color">` element in minimal DOM/test environments: neither `appearanceBootstrap` nor `applyAppearance` may throw (pinned in Task 2).
- Maskable icon safe-zone padding: `icon-maskable-512.png` must have opaque `#09090b` edge pixels and valid 512×512 PNG dimensions so Android adaptive masks never clip the mark (pinned in Task 1).

---

### Task 1: Web App Manifest and PNG App Icons

**Files:**
- Create: `frontend/public/manifest.webmanifest`
- Create: `frontend/public/icon-192.png`
- Create: `frontend/public/icon-512.png`
- Create: `frontend/public/icon-maskable-512.png`
- Create: `frontend/public/apple-touch-icon.png`
- Test: `frontend/src/routes/-pwa-manifest.test.ts`

**Interfaces:**
- Consumes: `frontend/public/favicon.svg` (Solarr sun + spines mark geometry)
- Produces: Static files in `frontend/public/` copied into `src/solarr/web/client/` on Vite build: `manifest.webmanifest`, `icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `apple-touch-icon.png`.

- [ ] **Step 1: Write the failing test in `frontend/src/routes/-pwa-manifest.test.ts`**

Create `frontend/src/routes/-pwa-manifest.test.ts` reading `frontend/public/manifest.webmanifest` and the generated PNG files via `node:fs`:
- Assert `manifest.webmanifest` parses as JSON with `name: 'Solarr'`, `short_name: 'Solarr'`, `display: 'standalone'`, `start_url: './'`, `scope: './'`, `background_color: '#09090b'`, `theme_color: '#09090b'`.
- Assert `icons` contains entries for `./icon-192.png` (`192x192`, `purpose: 'any'`), `./icon-512.png` (`512x512`, `purpose: 'any'`), and `./icon-maskable-512.png` (`512x512`, `purpose: 'maskable'`), all with `type: 'image/png'` and relative `./` paths.
- Parse the PNG signature (`89 50 4E 47 0D 0A 1A 0A`) and IHDR width/height bytes (offsets 16..24) for every icon in `manifest.icons` plus `apple-touch-icon.png` (`180x180`), asserting exact dimensions match.

- [ ] **Step 2: Run test to verify it fails**

Run: `vp -C frontend test run src/routes/-pwa-manifest.test.ts`
Expected: FAIL with `ENOENT` on `manifest.webmanifest`.

- [ ] **Step 3: Create `frontend/public/manifest.webmanifest` and generate the four PNG icons**

Write `frontend/public/manifest.webmanifest` with the exact fields above.
Render the four PNG icons from temporary SVG wrappers around the `favicon.svg` mark (`#f59e0b` sun, `#fafafa` spines on `#09090b` background) using `rsvg-convert`:
- `icon-192.png` (192×192) and `icon-512.png` (512×512): mark centered at ~75% of canvas on `#09090b` background.
- `icon-maskable-512.png` (512×512): mark centered at ~62% of canvas inside the maskable safe zone on opaque `#09090b` background.
- `apple-touch-icon.png` (180×180): mark centered at ~72% of canvas on opaque `#09090b` background.

- [ ] **Step 4: Run test to verify it passes**

Run: `vp -C frontend test run src/routes/-pwa-manifest.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/public/manifest.webmanifest frontend/public/icon-192.png frontend/public/icon-512.png frontend/public/icon-maskable-512.png frontend/public/apple-touch-icon.png frontend/src/routes/-pwa-manifest.test.ts
git commit -m "feat(frontend): add PWA web app manifest and app icons"
```

---

### Task 2: Document Head Metadata and Dynamic `theme-color` Sync

**Files:**
- Modify: `frontend/src/design/appearance.ts`
- Modify: `frontend/src/routes/__root.tsx`
- Test: `frontend/src/design/appearance.test.tsx`
- Test: `frontend/src/routes/-pwa-manifest.test.ts`

**Interfaces:**
- Consumes: `deploymentBasePath` from `frontend/src/api/deployment.ts`; static files from Task 1.
- Produces:
  - `themeColors: Readonly<Record<ResolvedTheme, string>>` exported from `frontend/src/design/appearance.ts` (`{ dark: '#09090b', 'high-contrast': '#ffffff', light: '#fafafa' }`).
  - Updated `appearanceBootstrapScript` and `applyAppearance(root, appearance, system)` that also sync `<meta name="theme-color">` content.
  - Updated `Route.options.head` in `frontend/src/routes/__root.tsx` emitting `manifest`, `apple-touch-icon`, `apple-mobile-web-app-capable`, `apple-mobile-web-app-title`, and `theme-color`.

- [ ] **Step 1: Write failing tests in `frontend/src/design/appearance.test.tsx` and `frontend/src/routes/-pwa-manifest.test.ts`**

In `frontend/src/design/appearance.test.tsx`:
- Add a test ensuring `runInNewContext(appearanceBootstrapScript, { document, window })` updates an existing `<meta name="theme-color">` tag's `content` to `#09090b` (dark), `#fafafa` (light), and `#ffffff` (high-contrast), and does not throw when no `<meta name="theme-color">` tag exists.
- Extend or add a test verifying `AppearanceProvider` updates `<meta name="theme-color">` live when switching between dark, high-contrast, and light themes.

In `frontend/src/routes/-pwa-manifest.test.ts`:
- Add a test calling `Route.options.head?.(...)` to assert the emitted `links` contain `{ href: '/manifest.webmanifest', rel: 'manifest' }` and `{ href: '/apple-touch-icon.png', rel: 'apple-touch-icon', sizes: '180x180' }`, and `meta` contains `apple-mobile-web-app-capable: 'yes'`, `apple-mobile-web-app-title: 'Solarr'`, and `theme-color: '#09090b'`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `vp -C frontend test run src/design/appearance.test.tsx src/routes/-pwa-manifest.test.ts`
Expected: FAIL on missing `theme-color` sync and missing head links/meta.

- [ ] **Step 3: Implement `themeColors` sync in `frontend/src/design/appearance.ts` and head tags in `frontend/src/routes/__root.tsx`**

In `frontend/src/design/appearance.ts`:
- Export `themeColors: Readonly<Record<ResolvedTheme, string>> = { dark: '#09090b', 'high-contrast': '#ffffff', light: '#fafafa' }`.
- Pass `themeColors` as a fifth serialized JSON argument into `appearanceBootstrap(key, dark, contrast, motion, colors)`; set `meta.setAttribute('content', colors[theme])` when `document.querySelector('meta[name="theme-color"]')` is present.
- In `applyAppearance(root, appearance, system)`, update `root.ownerDocument?.querySelector('meta[name="theme-color"]')?.setAttribute('content', themeColors[resolved])`.

In `frontend/src/routes/__root.tsx`:
- Add to `head().links`:
  - `{ href: `${deploymentBasePath()}/manifest.webmanifest`, rel: 'manifest' }`
  - `{ href: `${deploymentBasePath()}/apple-touch-icon.png`, rel: 'apple-touch-icon', sizes: '180x180' }`
- Add to `head().meta`:
  - `{ content: '#09090b', name: 'theme-color' }`
  - `{ content: 'yes', name: 'apple-mobile-web-app-capable' }`
  - `{ content: 'Solarr', name: 'apple-mobile-web-app-title' }`

- [ ] **Step 4: Run tests to verify they pass**

Run: `vp -C frontend test run src/design/appearance.test.tsx src/routes/-pwa-manifest.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/design/appearance.ts frontend/src/routes/__root.tsx frontend/src/design/appearance.test.tsx frontend/src/routes/-pwa-manifest.test.ts
git commit -m "feat(frontend): wire PWA head metadata and theme-color sync"
```

---

### Task 3: FastAPI Manifest Headers, Frontend Build, Changelog, and Full Verification

**Files:**
- Modify: `src/solarr/api/http/frontend.py`
- Modify: `src/solarr/api/http/frontend_cache.py`
- Test: `tests/test_frontend_host.py`
- Create: `docs/changelog/pwa-installability.md`

**Interfaces:**
- Consumes: `manifest.webmanifest` and PNG icons in `frontend/public/` (Task 1) and head metadata (Task 2).
- Produces: Registered `.webmanifest` → `application/manifest+json` MIME type, `Cache-Control: no-cache` on `.webmanifest` responses, rebuilt `src/solarr/web/client/` verified by `tools/check_frontend_artifact.py`, and changelog entry.

- [ ] **Step 1: Write the failing test in `tests/test_frontend_host.py`**

Add `test_frontend_serves_web_manifest_with_manifest_mime_type_and_no_cache(tmp_path: Path)`:
- Write a `manifest.webmanifest` into `_frontend(tmp_path / "frontend")`.
- Request `GET /manifest.webmanifest` via `TestClient(app)`.
- Assert status `200`, `content-type` starts with `application/manifest+json`, `cache-control == "no-cache"`, and `x-content-type-options == "nosniff"`.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_frontend_host.py -k web_manifest -v`
Expected: FAIL on missing `cache-control` (and potentially `content-type`).

- [ ] **Step 3: Implement MIME registration and cache header policy**

In `src/solarr/api/http/frontend.py`:
- Register `mimetypes.add_type("application/manifest+json", ".webmanifest", strict=False)` at module level (before `StaticFiles` / `app.frontend` serves `.webmanifest`).

In `src/solarr/api/http/frontend_cache.py`:
- In `FrontendCachePolicy.__call__`, set `headers["Cache-Control"] = "no-cache"` when `scope["path"].endswith(".webmanifest")` (in addition to `text/html`).

- [ ] **Step 4: Run backend test to verify it passes**

Run: `uv run pytest tests/test_frontend_host.py -k web_manifest -v`
Expected: PASS.

- [ ] **Step 5: Build frontend, verify artifact, add changelog, and run full verification gates**

1. Create `docs/changelog/pwa-installability.md`:
   ```markdown
   ### Added

   - Web app manifest, app icons, and theme-color metadata so the Solarr web interface can be installed as a standalone PWA on desktop and mobile browsers.
   ```
2. Run frontend build and artifact check:
   - `vp -C frontend run build`
   - `uv run python tools/check_frontend_artifact.py`
3. Run verification gates:
   - `vp run @solarr/frontend#check`
   - `vp run @solarr/frontend#test`
   - `uv run pytest tests/test_frontend_host.py tests/test_frontend_artifact.py`
   - `uv run ty check`
   - `uv run ruff check`

- [ ] **Step 6: Commit**

```bash
git add src/solarr/api/http/frontend.py src/solarr/api/http/frontend_cache.py tests/test_frontend_host.py docs/changelog/pwa-installability.md
git commit -m "feat(api): serve PWA manifest with manifest MIME type and no-cache"
```
