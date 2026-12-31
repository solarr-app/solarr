# Frontend PWA Installability — Short Design

## Intent

Make the Solarr web frontend installable as a standalone Progressive Web App on desktop and mobile browsers (Chrome, Edge, Android, iOS/macOS Safari) without introducing a service worker or client-side caching complexity.

## Goals, Non-Goals, and Anti-Goals

- **Goals:**
  - Satisfy modern browser PWA installability criteria (`manifest.webmanifest`, standard + maskable PNG icons, Apple touch icon, and mobile/theme metadata).
  - Work identically at root (`/`) and under any `SOLARR_WEB_BASE_PATH` sub-path deployment.
  - Keep browser chrome (`theme-color`) aligned with Solarr's light, dark, and high-contrast themes.
  - Serve `manifest.webmanifest` with `application/manifest+json` and `Cache-Control: no-cache` so manifest updates propagate cleanly.
- **Non-Goals:**
  - Offline app-shell caching, offline fallback pages, or background sync.
  - Push notifications, Web Share Target, or custom in-app install banners.
- **Anti-Goals:**
  - Adding a dummy or caching service worker that risks stale bundles, SSE stream interference, or sub-path scope bugs.

## Constraints

- Strict same-origin CSP in `src/solarr/api/http/frontend_cache.py` (`default-src 'self'`, hashed inline scripts only).
- `SOLARR_WEB_BASE_PATH` sub-path deployments (`deploymentBasePath()` in `frontend/src/api/deployment.ts` and `tools/hatch_build.py`).
- Static assets under `frontend/public/` are copied verbatim to `src/solarr/web/client/` and served by FastAPI's frontend mount.

## Approaches Considered

1. **Manifest + icons + head metadata only (Chosen)**
   - Ships `manifest.webmanifest` with relative URLs (`start_url: "./"`, `scope: "./"`), static PNG icons derived from `frontend/public/favicon.svg`, head `<link>`/`<meta>` tags, dynamic `theme-color` syncing, and FastAPI manifest content-type/cache headers.
   - *Trade-off:* No offline splash screen when the server is unreachable; zero service-worker caching or lifecycle risk.
   - *Why chosen:* Matches the user's goal directly—modern Chrome (108+ Android / 112+ Desktop), Edge, and Safari no longer require a service worker for installability.
2. **Manifest + icons + a pass-through service worker**
   - Adds a minimal no-cache `sw.js` solely for legacy Chromium (<108).
   - *Trade-off:* Unnecessary registration/update/sub-path scope overhead that Chrome itself discourages.

## Decided Design

- **Web App Manifest (`frontend/public/manifest.webmanifest`):**
  - `name`: `"Solarr"`, `short_name`: `"Solarr"`, `display`: `"standalone"`.
  - Relative URLs: `start_url: "./"`, `scope: "./"`, and relative icon `src` paths so the manifest works at `/` and under `SOLARR_WEB_BASE_PATH` without post-build rewriting.
  - `background_color`: `"#09090b"`, `theme_color`: `"#09090b"` (dark surface token; overridden at runtime by `<meta name="theme-color">` for light/high-contrast).
  - `icons`: `icon-192.png` (`192x192`, `any`), `icon-512.png` (`512x512`, `any`), and `icon-maskable-512.png` (`512x512`, `maskable`).
- **Icons (`frontend/public/`):**
  - Generated from `frontend/public/favicon.svg` (the Solarr sun + spines mark):
    - `icon-192.png` and `icon-512.png` (standard `any` icons on a dark `#09090b` rounded/full canvas with the dark-mode mark colors `#f59e0b` / `#fafafa` for strong contrast on light and dark OS launchers).
    - `icon-maskable-512.png` (mark scaled inside the central ~65% safe zone on `#09090b` so adaptive Android masks never clip it).
    - `apple-touch-icon.png` (`180x180`, opaque `#09090b` background with comfortable padding for iOS home screen).
- **Document Head & Theme Sync (`frontend/src/routes/__root.tsx`, `frontend/src/design/appearance.ts`):**
  - Add `<link rel="manifest" href="${deploymentBasePath()}/manifest.webmanifest">` and `<link rel="apple-touch-icon" sizes="180x180" href="${deploymentBasePath()}/apple-touch-icon.png">`.
  - Add `apple-mobile-web-app-capable` (`yes`), `apple-mobile-web-app-title` (`Solarr`), and `theme-color` meta tags (`#fafafa` for light, `#09090b` for dark, `#ffffff` for high-contrast).
  - Update the `theme-color` meta tag in `appearanceBootstrap` (pre-paint) and `applyAppearance` (runtime theme switches) so browser chrome and standalone title bars always match the resolved theme.
- **Host Headers (`src/solarr/api/http/frontend_cache.py`, `src/solarr/api/http/frontend.py`):**
  - Ensure `.webmanifest` is registered as `application/manifest+json` (or set explicitly) and `FrontendCachePolicy` sets `Cache-Control: no-cache` on `manifest.webmanifest` responses.
- **Changelog:**
  - Add a user-facing changelog fragment in `docs/changelog/`.

## Left to the Builder

- Exact icon rasterization tooling/script (ensuring clean crisp rendering from `favicon.svg` without adding runtime dependencies).
- Unit/integration tests covering manifest serving (`Content-Type`, `Cache-Control`, valid JSON/icon references), frontend head tags, `SOLARR_WEB_BASE_PATH` compatibility, and `theme-color` updates across themes.
- Verification via `vp run @solarr/frontend#check`, `vp run @solarr/frontend#test`, `uv run pytest`, `uv run ty check`, and `uv run ruff check`.
