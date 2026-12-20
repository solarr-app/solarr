# ADR-0030: build the web client separately and ship it inside the Python host

- Status: accepted for Phase 3; build-artifact storage superseded by ADR-0033
- Date: 2026-08-24
- Scope: frontend toolchain, generated API contract, browser authentication and production hosting
- Builds on: ADR-0018 and PLAN.md Phase 3

## Context

Phase 3 needs a modern TypeScript development loop without turning Solarr into
two production applications. The existing Docker, wheel and `uvx` surfaces run
one FastAPI process on one port. Adding a Node server or independent static-file
service would introduce another deployment, origin, health check and failure
mode solely to serve immutable files.

The planned Vite+ and TanStack Start versions are pre-1.0 integrations. The
first slice must therefore prove the exact pins, retain an ordinary Vite/pnpm
escape path, and keep build-time server output out of the runtime package.
The browser also needs an authentication mechanism that does not persist the
API key in JavaScript-readable storage.

## Decision 1: Vite+ owns a pinned pnpm workspace

The repository pins Node 24.19.0, pnpm 11.22.0, Vite+ 1.0.0-rc.0 and exact frontend
dependencies (toolchain updated 2026-09-24). The pnpm catalog aligns Vite+ core
and Vitest 5.0.1 across the workspace. Build tooling invokes pnpm directly;
the container installs its pinned version without relying on Vite+'s removed
Corepack shim. `frontend/` contains the TanStack Start SPA and root Vite+
configuration points workspace commands at it. The Vite package name resolves
to Vite+ core, so the configuration and package scripts retain an ordinary
Vite-shaped escape path if the preview integration later blocks upgrades.

TanStack's prerender server is bundled with `ssr.noExternal`; its output lives
outside `frontend/`, where pnpm would otherwise not expose React to that
temporary server. The successful build emits `src/solarr/web/client/index.html`
and fingerprinted `/assets/*`. TanStack's generated server bundle is a build
intermediate: it is ignored and explicitly excluded from the wheel. ADR-0033
supersedes the original checked-in-client mechanism while retaining the same
single-process production boundary.

## Decision 2: FastAPI is the only production server

The wheel includes the static client. FastAPI serves it at `/`, gives unknown
browser navigation paths the SPA shell, reserves `/api`, compatibility,
OpenAPI, SignalR and asset namespaces for their existing owners, and returns a
real 404 for unknown API or asset paths. Fingerprinted assets are immutable for
one year; the HTML shell is never cached.

This keeps Docker, wheel and `uvx` installs at one Python process, one port and
one origin. It avoids CORS and coordinated deployment/versioning between an API
and a second web server. A separate CDN or static server remains possible only
after measured scale or deployment requirements justify changing this
boundary.

## Decision 3: OpenAPI is the frontend contract

> The document now lives at `src/solarr/openapi.json`
> ([ADR-0072](0072-python-sdk-and-standalone-cli.md)); the frontend points to it.

`tools/export_native_openapi.py` deterministically exports the native FastAPI
schema to `frontend/openapi.json`. Hey API generates the checked-in TypeScript
client from that file. The pre-push gates compare both the schema and a clean
regeneration, so native API drift or hand-edited generated files fail before
push. Handwritten frontend code may compose generated operations, but it does
not own endpoint strings or call compatibility routes.

## Decision 4: browsers exchange the API key for an HttpOnly session cookie

> Superseded in part by [ADR-0054](0054-user-accounts-and-built-in-roles.md):
> browsers now sign in with a username and password and the cookie carries a
> server-side session token, not the key. The API key signs in only to create
> the first account. The Origin rule below still applies.

The existing `X-Api-Key` contract remains unchanged for CLI and automation.
The SPA posts the key once to the native session endpoint and receives an
HttpOnly, SameSite-strict cookie. Cookie-authenticated unsafe requests must
carry an exact same-origin `Origin`; header-authenticated clients remain
unaffected. The tracer stores neither the key nor a bearer token in browser
JavaScript storage.

## Consequences

- Decision 3 made structural on 2026-08-24: native responses the web client
  reads are declared Pydantic models (`src/solarr/api_models.py`), so OpenAPI
  publishes named components instead of open records and the browser maps a
  checked shape rather than parsing `unknown`.
- Frontend development needs Node and pnpm; production does not.
- A distribution build compiles the frontend before assembling release wheels
  or Docker images (ADR-0033).
- FastAPI must remain at 0.138 or newer for its low-priority frontend router.
- Phase 3.0 intentionally supplies only a localized, keyboard-operable health
  tracer. Semantic tokens, React Aria wrappers and the application shell remain
  Phase 3.1 work and are not introduced by this decision.

## Rejected alternatives

1. **Run TanStack Start as a production Node server.** Solarr has no TypeScript
   backend and gains no product capability from a second runtime.
2. **Put nginx or another static server beside FastAPI.** It creates a second
   deployable service and origin boundary for a small embedded application.
3. **Store the API key in local or session storage.** Any script running in the
   origin could read the long-lived credential.
4. **Hand-maintain API types or fetch paths.** They would drift from the native
   contract and make the compatibility surface an attractive shortcut.
