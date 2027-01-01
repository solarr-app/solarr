# Slice 3 — Fold `/add` into `/discover` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Unify title intake inside `/discover` for Admins and Editors — requiring explicit Default add destinations before adding new titles, opening a Seerr-style compact Add modal pre-filled with those defaults (allowing per-add overrides submitted through `POST /api/v1/requests` so every Discover add stays tracked in `/requests`), overlaying live operator library status on `CandidateGrid` and `DiscoverySpotlight` via chunked batch resolution, surfacing `Open in Library` (including 0-file held titles and read-only Viewers), and cleanly retiring `/add` from the sidebar with a `replace` redirect to `/discover`.

**Architecture:** Place operator resolution in Layer 9 (`src/solarr/requests/resolve.py`, backed by a public bulk `operator_states()` snapshot on `RequestStatusService` in `src/solarr/requests/status.py`, wired in `src/solarr/api/services.py` alongside `browsed`, `being_removed`, and `bridge_cache`, preserving `test_architecture.py` `library:8 < requests:9 < api:10` and `CLOSED_TO_STORAGE`) and expose `GET /api/v1/library/resolve` + `POST /api/v1/library/resolve/batch` behind `LibraryRead` in `src/solarr/api/library/routes.py`. Extend `POST /api/v1/requests` with optional operator-only destination/option overrides (`root_folder`, `profile`, `minimum_availability`, `numbering` — `403` for Requesters!) and open read-only `GET /api/v1/requests/defaults` to `LibraryManage` (keeping `PUT` Admin-only `SettingsManage`) so Editors also get pre-filled defaults in the compact Add modal. Extract shared `add-form.tsx` for Import and Command Palette, centralize resolution-aware operator action eligibility across `TitleAction`, `QuickInspect`, `SeasonRequestBar`, and `TitleStage`, overlay chunked batch statuses across all loaded `CandidateGrid` pages and `DiscoverySpotlight`, and retire `/add` into a `replace` redirect to `/discover`.

**Tech Stack:** Python 3.12+ (FastAPI, Pydantic, pytest, `ty`, `ruff`), React 19 + TypeScript (TanStack Router, TanStack Query, React Aria, Lingui i18n, Tailwind CSS v4, Vite+ / Vitest), OpenAPI/TS/Python SDK codegen, `solarr-cli`.

**Spec:** `docs/superpowers/specs/2027-01-01-frontend-backend-surfaces-and-media-tabs-design.md` (Slice 3 + Documentation Updates)

## Global Constraints

- Dependency direction: app → parser, never parser → app.
- Layer ordering (`tests/test_architecture.py`): `library` (8) < `requests` (9) < `api` (10); `solarr.library` never imports `solarr.requests`; `CLOSED_TO_STORAGE` forbids importing from storage inside restricted layers; API subject routers never import another subject's routes.
- No `if is_tv:` / `if is_audiobook:` conditionals in core engine code — all media-type refusal/status/bridge/availability/numbering behavior goes through `MediaTypeRegistry` / `DiscoveryService` / media-type modules.
- Requester privacy boundary (ADR-0094): `RequestableTitleResponse`, `RequestCandidateResponse`, `RemainingRequestsResponse`, and `OwnRequestResponse` stay completely library-free; `GET /api/v1/library/resolve` and `POST /api/v1/library/resolve/batch` require `LibraryRead` (`403` for Requesters, POST Origin enforcement intact); `GET /api/v1/requests/defaults` requires `LibraryManage` (`403` for Requesters and Viewers); `POST /api/v1/requests` rejects any override field from `requests.own` principals with `403`; the frontend NEVER calls `library/resolve`, `library/resolve/batch`, or `requests/defaults` for Requesters.
- Contract sync (`AGENTS.md`, `docs/development.md`): Regenerate `src/solarr/openapi.json`, `frontend/src/api/generated/*`, and `packages/sdk-python/*`; add `solarr library resolve` using `Argument("--media-kind", "query", ..., required=True, wire="kind")` + `--namespace` + `--value` and `wait=PLUGIN_WAIT_SECONDS` (JSON via `--output json`); register `POST /api/v1/library/resolve/batch` in `tests/test_cli_sync.py` `NO_COMMAND` as a UI batch overlay; pass `test_native_contract.py`, `test_cli_sync.py`, and `test_cli_operations.py`.
- Optional media kinds (ADR-0093): Disabled media kinds return `addable: false, unavailable_reason: "kind_off"` on resolve and never leak into batch overlays.
- Never edit `CHANGELOG.md`; add a dedicated fragment under `docs/changelog/`.
- Design system & WCAG 2.2 AA (`DESIGN.md`): Unconditional React hooks (`usePermission`, `useQueries`), accessible dialogs/buttons, responsive validation at `320×568`, `390×844`, and `1440×900`, and desktop + phone verification screenshots attached directly to the PR.

## Review Focus

- **Requester override refusal (`403`) & Requester defaults-before-`find_held` ordering:** Any Requester sending `root_folder`, `profile`, `minimum_availability`, or `numbering` on `POST /api/v1/requests` must be rejected with `403` before touching the library; Requesters without defaults must still fail with `not_set_up` BEFORE `find_held()` (preserving `tests/test_title_requests.py:869–922`). Non-Requester operators on a held target skip `defaults is None` (while still requiring explicit defaults on new unheld targets), validate invalid folder/profile/domain/stage/numbering overrides cleanly (`422`), and track customized adds in `/requests`. *(Pinned in Task 1.)*
- **Transient provider failure (`503 source_unavailable`) vs unbridged identity & per-part `refused_parts`:** Catch `SourceUnavailable` directly from `resolve_requestable` (do NOT route through `RequestService._resolve()`), returning coded `503 source_unavailable` rendered as a retryable error across `TitleAction`, `QuickInspect`, AND `SeasonRequestBar` — NEVER `unbridged` and NEVER enabling `Add` (even if a season was selected prior to a refetch/error transition). On held divided titles, evaluate BOTH whole-title and per-part `module.request_refusal`, returning `refused_parts: list[str]` so valid seasons remain selectable while individually refused seasons are non-selectable. *(Pinned in Tasks 1 & 3.)*
- **Batch ambiguity/cold-cache semantics & chunked multi-page `CandidateGrid` + `DiscoverySpotlight` overlays:** Batch matching canonicalizes identifiers, unions stored + summary + warm `bridge_cache` identifiers, and omits conflicting/ambiguous targets (invalidating batch overlays when single-title resolve learns a new bridge); frontend uses unconditional `useQueries` over ≤50-item chunks across ALL loaded `CandidateGrid` pages AND `DiscoverySpotlight` slides with ZERO calls for Requesters; `trackedRequestsKey` is excluded from SSE reconnect refetches (`live.ts`). *(Pinned in Tasks 1, 2 & 4.)*
- **Compact Add modal for Admins & Editors (pre-filled defaults + overrides, zero modal on held targets, explicit defaults-required callout):** Admins and Editors (both able to read `GET /api/v1/requests/defaults`) get the compact Add modal pre-filled with configured defaults when clicking `Add` on a new unheld title, submitting through `POST /api/v1/requests` with overrides; when defaults are unset on an unheld title, `QuickInspect` & `RequestTitlePage` show an explicit prompt to set Default add destinations (linking to `/settings/general#requests` for `settings.manage`, or admin hint for Editors); on held targets, clicking `Add` submits directly without a destination modal and shows `Open in Library`. *(Pinned in Task 3.)*
- **Requester `/add` privacy, Editor parity & complete web-verify coverage on `/add` retirement:** Requesters hitting `/add` keep getting `404` (`closeToRequesters` runs before route `beforeLoad`), Admins/Editors/Viewers hitting `/add?kind=series&query=severance` or unqualified `/add?query=dune` redirect (`replace: true`) to `/discover`, Command Palette keeps in-palette cross-kind search + shared `AddForm` modal while fallback search opens `/discover?query=…`, Import keeps `AddForm` with `withoutSearch`, and ALL five browser spec files (`journeys.mjs`, `quality.mjs`, `audiobooks.mjs` [running palette check from Manage], `run.mjs`, `requester.mjs` including `requester-library-link` + line 717) plus `tools/ui_map.mjs` stay green. *(Pinned in Tasks 5 & 6.)*

---

## File Map

**Backend:**
- `src/solarr/requests/status.py` — add public bulk `OperatorTargetState` dataclass and `RequestStatusService.operator_states(targets, *, removing)` taking ONE `_reading()` snapshot, preserving `so_far`, and handling missing details and zero-file targets independently of `holdings()`.
- `src/solarr/requests/resolve.py` (new, Layer 9) — `OperatorTargetStatus`, `UnavailableReason`, `ResolvedOperatorTarget`, `OperatorResolution`, `BatchResolveItem`, `BatchResolveMatch`, `OperatorResolveService` (single-title resolution with `resolve_requestable` + direct `SourceUnavailable` handling, `HeldTitleFinder`, `being_removed`, whole-title + per-part `request_refusal`, `operator_states()`, and bounded local-only batch lookup canonicalizing identifiers, unioning stored/summary/warm-`bridge_cache` IDs, and omitting ambiguous matches).
- `src/solarr/requests/service.py` — support optional operator-only `RequestOverrides(root_folder_key, profile_key, minimum_availability, numbering)` on `request()` / `_resolve()` / `_record()` / `_add()`, refusing overrides from `requests.own` principals (`403`), validating folder/profile/domain/availability/numbering cleanly, preserving `defaults is None` BEFORE `find_held()` for Requesters, and skipping `defaults is None` for non-Requester operators ONLY when `target is not None` (already held).
- `src/solarr/api/requests/{models,routes}.py` — add optional override fields to `RequestTitleBody` (`root_folder`, `profile`, `minimum_availability`, `numbering`), map validation errors cleanly, and change `GET /api/v1/requests/defaults` dependency from `SettingsManage` to `LibraryManage` (keeping `PUT /api/v1/requests/defaults` `SettingsManage`).
- `src/solarr/api/kernel.py`, `src/solarr/api/services.py`, `src/solarr/api/app.py` — wire `operator_resolve: OperatorResolveService` onto `Runtime` in `services.py` sharing `browsed`, `being_removed`, and `bridge_cache`.
- `src/solarr/api/library/{models,routes}.py` — `GET /api/v1/library/resolve` (`operation_id="resolveLibraryTitle"`, `LibraryRead`) and `POST /api/v1/library/resolve/batch` (`operation_id="resolveLibraryBatch"`, `LibraryRead`, max 50 items).
- `packages/cli/src/solarr_cli/commands.py` — add `solarr library resolve` (`--media-kind` wired to `kind`, `--namespace`, `--value`, `wait=PLUGIN_WAIT_SECONDS`).
- `tests/test_library_resolve.py` (new), `tests/test_accounts.py`, `tests/test_cli_sync.py`, `tests/test_cli_operations.py`, `tests/test_title_requests.py`, `tests/test_request_routes.py`, `tests/test_architecture.py`.

**Generated contracts:**
- `src/solarr/openapi.json`, `frontend/src/api/generated/*`, `packages/sdk-python/*`, `frontend/src/routeTree.gen.ts`

**Frontend:**
- `frontend/src/api/{reads,queries,live,mutations,removals,request-jobs}.ts` — `OperatorTargetStatus`, `UnavailableReason`, `OperatorTarget`, `LibraryResolve`, `LibraryResolveBatchEntry`, `libraryResolveKey`, `libraryResolveBatchKey`, `libraryResolveQuery`, `libraryResolveBatchQuery`; add optional overrides to `useRequestTitle`; add `['library-resolve']` to `alsoStale` in `live.ts` (`activity`, `library`, `queue`, `target`, `media-kinds`), exclude `trackedRequestsKey` from `caughtUp()` reconnect refetches (`enabled: false` on `trackedRequestsQuery`), and invalidate `libraryResolveKey` in `mutations.ts` (`useAddTarget`, `useStartSearchOperations`, `useRequestTitle`, `useRemoveRequest`) and `removals.ts` (`useStartRemoval`, `refreshAfterRemoval`).
- `frontend/src/features/requests/add-request-modal.tsx` (new) — Seerr-style compact Add modal for Admins & Editors pre-filled with configured defaults (`requestDefaultsQuery`, `rootFoldersQuery`, `qualityProfilesQuery`, `mediaKindsQuery`), showing root folder, quality profile (filtered to kind's quality domain), minimum availability (when kind has stages), numbering (when kind has choices), and selected seasons pill summary (for TV), submitting via `POST /api/v1/requests` with overrides.
- `frontend/src/features/requests/{title-request,title-action,quick-inspect,request-title-page,season-guide,title-stage,use-season-choice,request-status}.tsx` — centralized resolution-aware action matrix across `TitleAction`, `QuickInspect`, `SeasonRequestBar`, and `TitleStage`; per-part `refusedParts` handling; compact Add modal on unheld titles with configured defaults; explicit "Set default add destinations" prompt when defaults are unset; direct one-click Add + `Open in Library` on held titles; Viewer read-only `Open in Library`; zero `library/resolve` or `requests/defaults` calls for Requesters.
- `frontend/src/features/requests/{use-operator-overlay.ts,candidate-grid.tsx,discovery-card.tsx,discovery-feed.tsx,discovery-spotlight.tsx,my-requests-page.tsx}` — unconditional chunked `useQueries` (≤50 items/chunk) batch operator overlay on `CandidateGrid` (across all loaded pages) and `DiscoverySpotlight` slides, gated on `usePermission('library.read')`.
- `frontend/src/features/add-form.tsx` (new) — extracted `AddForm`, `useSearchAdded`, `AddOutcome`, `Outcome`, `CandidateCredits`, `CandidateExternalLink`, `candidateExternalLink`, `AddSearchForm`, `AddResults` for Import (`import-add.tsx`, preserving `withoutSearch`) and Command Palette (`command-palette.tsx`).
- `frontend/src/shell/navigation.ts`, `frontend/src/routes/add.tsx` (redirect route), delete `frontend/src/routes/add.lazy.tsx` & `frontend/src/features/add-page.tsx` (migrating tests to `add-form.test.tsx`), `frontend/src/features/empty-library.tsx`, `frontend/src/features/library-page.tsx`, `frontend/src/i18n/message-manifest.ts` (+ Lingui catalogs).

**Docs & Browser Verification:**
- `DESIGN.md`, `PLAN.md`, `docs/adr/0094-requester-role.md`, `docs/cli.md`, `docs/setup.md`, `docs/ui-verification.md`
- `docs/changelog/slice-3-discover-unified-intake.md` (new)
- `tools/ui_map.mjs`
- `docker/web-verify/specs/{journeys,quality,audiobooks,run,requester}.mjs`

---

### Task 1: Bulk Status Snapshot, Operator Resolution Endpoints (`GET /api/v1/library/resolve` & `POST /api/v1/library/resolve/batch`), `POST /api/v1/requests` Operator Overrides & Editor Defaults Read

**Files:**
- Modify: `src/solarr/requests/status.py` (`OperatorTargetState`, `RequestStatusService.operator_states(targets, *, removing)`)
- Create: `src/solarr/requests/resolve.py` (`OperatorResolveService`)
- Modify: `src/solarr/requests/service.py` (`RequestOverrides`, `_record` / `_resolve` / `_add` override validation + held-title operator defaults exception while preserving Requester defaults-before-`find_held` ordering)
- Modify: `src/solarr/api/requests/{models,routes}.py` (optional override fields on `RequestTitleBody`, `GET /api/v1/requests/defaults` → `LibraryManage`)
- Modify: `src/solarr/api/kernel.py`, `src/solarr/api/services.py`, `src/solarr/api/app.py` (wire `operator_resolve` on `Runtime` sharing `browsed`, `being_removed`, `bridge_cache`)
- Modify: `src/solarr/api/library/{models,routes}.py` (`GET /api/v1/library/resolve`, `POST /api/v1/library/resolve/batch`)
- Test: `tests/test_library_resolve.py` (new), `tests/test_title_requests.py`, `tests/test_request_routes.py`, `tests/test_accounts.py`, `tests/test_architecture.py`

**Interfaces:**
- Produces:
  - `OperatorTargetStatus = Literal["removing", "downloading", "searching", "partly_available", "available", "monitored", "unmonitored"]`
  - `UnavailableReason = Literal["unbridged", "ambiguous", "removing", "kind_off", "refused"]`
  - `RequestStatusService.operator_states(targets: Collection[LibraryTarget], *, removing: Collection[LibraryTarget] = ()) -> Mapping[LibraryTarget, OperatorTargetState]` — ONE `_reading()` snapshot, handles missing `details` and 0-file targets independently of `holdings()`, exact precedence: `removing > downloading > searching > partly_available > available (preserving so_far) > monitored > unmonitored`.
  - `GET /api/v1/library/resolve?kind=<kind>&namespace=<ns>&value=<val>` (`operation_id="resolveLibraryTitle"`, `dependencies=[LibraryRead]`):
    - Returns `LibraryResolveResponse(target, native, addable, unavailable_reason, refused_parts)` where `refused_parts: list[str]` reports per-part keys refused by `module.request_refusal(target, metadata, (part,))` on a held divided title.
    - Catches `SourceUnavailable` directly from `resolve_requestable` → `503` (`code="source_unavailable"`) — NEVER `unbridged`!
    - Disabled kind → `kind_off`; active removal → `removing` (`target` present); `CannotTell` → `ambiguous`; whole-title refusal → `refused`; missing/unbridged → `unbridged`.
  - `POST /api/v1/library/resolve/batch` (`operation_id="resolveLibraryBatch"`, `dependencies=[LibraryRead]`, `max_length=50`):
    - Local-only lookup (ZERO outbound provider calls): canonicalizes IDs, unions `held_identifiers` + `TargetMetadataStore.summaries()` + warm `bridge_cache`, omits disabled kinds and ambiguous multi-target conflicts, resolves statuses in one `operator_states()` snapshot.
  - `POST /api/v1/requests` optional overrides (`root_folder`, `profile`, `minimum_availability`, `numbering`):
    - Rejected with `403` for `requests.own` principals (Requesters) BEFORE touching library/discovery.
    - Accepted for `library.manage` / `requests.view` principals, validated cleanly (`422` for unknown folder, wrong-domain/unknown profile, invalid availability stage, or invalid numbering choice; applied via `DiscoveryService.resolve(..., numbering=...)`, `availability_adds`, and `place(..., root_folder_key=..., profile_key=...)`) and recorded as standard tracked rows in `/requests`!
    - In `_record()`: Requesters (`requests.own`) check `defaults is None` BEFORE `find_held()`; non-Requester operators check `find_held()` inside the serialized write transaction, skipping `defaults is None` ONLY when `target is not None` (new unheld titles STILL require saved `defaults` even if overrides are supplied, or require defaults configured for the kind!). Wait — pin explicitly: saved `defaults` are required for new unheld titles (`defaults is None` → `409 not_set_up`), and overrides customize the placement when defaults exist!
  - `GET /api/v1/requests/defaults` requires `LibraryManage` (Admins + Editors; `403` for Requesters and Viewers); `PUT /api/v1/requests/defaults` stays `SettingsManage` (Admin-only).

- [ ] **Step 1: Write failing tests in `tests/test_library_resolve.py`, `tests/test_title_requests.py`, `tests/test_request_routes.py`, and `tests/test_accounts.py`**

Cover:
- `GET /api/v1/library/resolve`: bridged TMDB→TVDB native ID, 0-file held target, all 7 status precedences + `so_far` + missing `TargetDetails`, mixed valid + refused TV seasons (`refused_parts`), `unbridged` / `ambiguous` / `removing` / `kind_off` / whole-title `refused`, `503 source_unavailable` on `SourceUnavailable`, permissions (Admin/Editor/Viewer/API key `200`, Requester `403`, signed-out `401`), `EXPECTED_ACCESS` update in `tests/test_accounts.py`.
- `POST /api/v1/library/resolve/batch`: 0-file/searching/downloading/available/removing matches, ZERO provider calls, disabled-kind & ambiguity omission, warm vs cold `bridge_cache`, >50 items `422`, Requester `403`, cookie POST `Origin` check.
- `POST /api/v1/requests` overrides & `GET /api/v1/requests/defaults`:
  - Admin & Editor submit `POST /api/v1/requests` with custom `root_folder`, `profile`, `minimum_availability` (movie), and `numbering` (series) → committed with overridden destination/options AND recorded in `/requests`!
  - Requester sending ANY override field (`root_folder`, `profile`, `minimum_availability`, `numbering`) gets `403` before touching discovery/library.
  - Invalid override (unknown folder, audio profile on movie, unknown availability stage, unknown numbering) returns `422`.
  - Editor calls `GET /api/v1/requests/defaults` (`200`) and gets `403` on `PUT /api/v1/requests/defaults`; Viewer & Requester get `403` on both.
  - Held-title request without defaults: Admin & Editor succeed on held target with `defaults is None`; Requester STILL fails with `409 not_set_up` BEFORE `find_held()`; Admin/Editor on new unheld target with `defaults is None` STILL fails with `409 not_set_up`; mid-resolution race test when target is removed or role changes before `_record()`.

- [ ] **Step 2: Run tests to verify RED**

Run: `.venv/bin/pytest tests/test_library_resolve.py tests/test_title_requests.py tests/test_request_routes.py tests/test_accounts.py -k "resolve or override or held_without_defaults or defaults or expected_access" -v`
Expected: FAIL.

- [ ] **Step 3: Implement `operator_states()`, `resolve.py`, `RequestOverrides` in `service.py`, `services.py` wiring, and API routes**

- Implement `OperatorTargetState` and `RequestStatusService.operator_states()` in `src/solarr/requests/status.py`.
- Implement `OperatorResolveService` in `src/solarr/requests/resolve.py` (Layer 9, zero media-type conditionals).
- Implement `RequestOverrides` validation & placement in `src/solarr/requests/service.py` + `src/solarr/api/requests/{models,routes}.py` (updating `GET /api/v1/requests/defaults` to `LibraryManage`).
- Wire `operator_resolve` in `src/solarr/api/services.py`, `kernel.py`, `app.py`, and add library resolve routes in `src/solarr/api/library/{models,routes}.py`.

- [ ] **Step 4: Run tests, architecture checks, `ty`, and `ruff`**

Run: `.venv/bin/pytest tests/test_library_resolve.py tests/test_title_requests.py tests/test_request_routes.py tests/test_request_switch.py tests/test_accounts.py tests/test_architecture.py -q && .venv/bin/ty check && .venv/bin/ruff check`
Expected: PASS, zero errors.

- [ ] **Step 5: Commit Task 1**

```bash
git add src/solarr/requests/ src/solarr/api/ tests/
git commit -m "feat(library): add operator resolve endpoints, per-part refusals, and request override options"
```

---

### Task 2: Contract Regeneration, `solarr library resolve` CLI, Frontend Resolve Queries, SSE & Removal Invalidation

**Files:**
- Regenerate: `src/solarr/openapi.json`, `frontend/src/api/generated/*`, `packages/sdk-python/*`
- Modify: `packages/cli/src/solarr_cli/commands.py` (`solarr library resolve` with `Argument("--media-kind", "query", ..., required=True, wire="kind")`, `--namespace`, `--value`, `wait=PLUGIN_WAIT_SECONDS`), `tests/test_cli_sync.py` (`POST /api/v1/library/resolve/batch` in `NO_COMMAND` with rationale), `tests/test_cli_operations.py`
- Modify: `frontend/src/api/{reads,queries,live,mutations,removals,request-jobs}.ts`
- Test: `tests/test_native_contract.py`, `tests/test_cli_sync.py`, `tests/test_cli_operations.py`, `frontend/src/api/live.test.ts`, `frontend/src/api/mutations.test.tsx`

**Interfaces:**
- Consumes: `GET /api/v1/library/resolve`, `POST /api/v1/library/resolve/batch`, `POST /api/v1/requests` overrides from Task 1.
- Produces:
  - CLI command `solarr library resolve --media-kind <kind> --namespace <ns> --value <val>` (`--output json`, `wait=PLUGIN_WAIT_SECONDS`, offline `--database` refusal test).
  - Frontend exports:
    - `libraryResolveKey = ['library-resolve'] as const`, `libraryResolveBatchKey = ['library-resolve', 'batch'] as const`
    - `libraryResolveQuery(kind, namespace, value)` and `libraryResolveBatchQuery(items)`
    - `useRequestTitle` accepts optional `{ rootFolder?, profile?, minimumAvailability?, numbering? }` overrides and invalidates `libraryResolveKey`.
    - `live.ts`: `alsoStale` adds `libraryResolveKey` for `activity`, `library`, `queue`, `target`, `media-kinds`; `caughtUp()` excludes `trackedRequestsKey[0]` (`'request-jobs'`); `trackedRequestsQuery` sets `enabled: false` so SSE reconnect never wipes client-only notices.
    - `mutations.ts` (`useAddTarget`, `useStartSearchOperations`, `useRequestTitle`, `useRemoveRequest`) and `removals.ts` (`useStartRemoval`, `refreshAfterRemoval`) invalidate `libraryResolveKey`.

- [ ] **Step 1: Regenerate OpenAPI, Python SDK, and frontend TS client**

Run:
1. `.venv/bin/python tools/export_native_openapi.py`
2. `.venv/bin/python tools/generate_python_sdk.py`
3. `cd frontend && ./node_modules/.bin/openapi-ts -f hey-api.config.ts`

- [ ] **Step 2: Write failing CLI and frontend cache/SSE/removal tests**

- `tests/test_cli_operations.py`: `solarr library resolve --media-kind movie --namespace tmdb --value ... --output json` against real host + offline `--database` refusal.
- `frontend/src/api/live.test.ts` & `mutations.test.tsx`: `changeQueryKeys` includes `['library-resolve']` for `activity`, `library`, `queue`, `target`, `media-kinds`; SSE reconnect does NOT invalidate `['request-jobs']`; `useAddTarget`, `useStartSearchOperations`, `useRequestTitle` (with overrides), `useRemoveRequest`, `useStartRemoval`, and `refreshAfterRemoval` invalidate `libraryResolveKey`.

- [ ] **Step 3: Run tests to verify RED**

Run: `.venv/bin/pytest tests/test_cli_sync.py tests/test_cli_operations.py -k "resolve or cli_sync" -v` and `cd frontend && ./node_modules/.bin/vp test run --testTimeout=15000 src/api/live.test.ts src/api/mutations.test.tsx`
Expected: FAIL.

- [ ] **Step 4: Implement CLI command, `NO_COMMAND` entry, TS readers/queries, override mutation, and SSE/removal invalidations**

- Add `library resolve` in `packages/cli/src/solarr_cli/commands.py` and `POST /api/v1/library/resolve/batch` in `tests/test_cli_sync.py` `NO_COMMAND`.
- Implement TS readers/queries/mutations/SSE/removal updates in `frontend/src/api/{reads,queries,live,mutations,removals,request-jobs}.ts`.

- [ ] **Step 5: Run contract checks, backend tests, `ty`, `ruff`, and frontend tests + `vp check`**

Run: `.venv/bin/python tools/export_native_openapi.py --check && .venv/bin/python tools/generate_python_sdk.py --check && .venv/bin/python tools/check_frontend_generated.py && .venv/bin/pytest tests/test_native_contract.py tests/test_cli_sync.py tests/test_cli_operations.py -q && .venv/bin/ty check && .venv/bin/ruff check && (cd frontend && ./node_modules/.bin/vp test run --testTimeout=15000 src/api/live.test.ts src/api/mutations.test.tsx && ./node_modules/.bin/vp check)`
Expected: PASS.

- [ ] **Step 6: Commit Task 2**

```bash
git add src/solarr/openapi.json packages/ frontend/src/api/ tests/
git commit -m "feat(api): add library resolve SDK/CLI, request override mutation, and reconnect-safe SSE invalidation"
```

---

### Task 3: Seerr-Style Compact Add Modal & Centralized Resolution-Aware Action Matrix (`RequestTitlePage`, `QuickInspect`, `SeasonRequestBar`, `TitleStage`)

**Files:**
- Create: `frontend/src/features/requests/add-request-modal.tsx` (compact Add modal for Admins & Editors pre-filled with configured defaults from `requestDefaultsQuery` + `rootFoldersQuery` + `qualityProfilesQuery` + `mediaKindsQuery`, allowing overrides for root folder, quality profile, minimum availability, and numbering, displaying selected seasons pills for TV, and submitting via `POST /api/v1/requests`!)
- Modify: `frontend/src/features/requests/title-request.tsx` (wire `libraryResolveQuery` ONLY when `usePermission('library.read')` is true; centralize `operatorResolution`, `canSubmit`, `canChooseSeasons`, `refusedParts`, `needsAddModal`, `isResolutionPending`, `resolutionError`, and duplicate-add suppression; invalidate `libraryResolveBatchKey` when a new `native` bridge resolves)
- Modify: `frontend/src/features/requests/use-season-choice.ts` (consume centralized `request.canChooseSeasons` and `request.refusedParts` so `QuickInspect`, `SeasonGuide`, and `SeasonRequestBar` all stay in lockstep — blocking submit during pending/failed resolution even after season selection, blocking season checkboxes when defaults are unset on an unheld series, and excluding refused seasons cleanly!)
- Modify: `frontend/src/features/requests/title-action.tsx` (strict 5-state action matrix: resolution pending/`503` retry/`addable: false` precedence → explicit "Set default add destinations" link/callout when `target === null && !setUp` → primary `Add <kind>` opening `AddRequestModal` when `target === null && setUp` → held title direct one-click `Add` + `Open in Library` → complete title `Open in Library` + `Available`; Viewer read-only `Open in Library`)
- Modify: `frontend/src/features/requests/season-guide.tsx` (non-selectable refused-season hint for `refusedParts`)
- Modify: `frontend/src/features/requests/title-stage.tsx` (reconcile operator target status badge with `holding` so `TitleStage` never renders contradictory badges)
- Modify: `frontend/src/features/requests/quick-inspect.tsx` & `frontend/src/features/requests/request-title-page.tsx` (mount `AddRequestModal` for Admins/Editors on unheld titles; gate `QuickInspect`'s open-parts check and `SeasonRequestBar` on centralized `request` eligibility)
- Modify: `frontend/src/features/requests/request-status.tsx` (`OperatorTargetStatusBadge` for all 7 operator states)
- Modify: `frontend/src/i18n/message-manifest.ts` (+ Lingui extract & compile)
- Test: `frontend/src/features/requests/add-request-modal.test.tsx` (new), `frontend/src/features/requests/request-title-page.test.tsx`, `frontend/src/features/requests/quick-inspect.test.tsx`

**Interfaces:**
- Consumes: `libraryResolveQuery`, `libraryResolveBatchKey`, `useRequestTitle` with overrides (Task 2), `requestDefaultsQuery` (accessible to Admins + Editors from Task 1).
- Produces:
  - `AddRequestModal`: clean, compact modal pre-filled with configured defaults (`rootFolder`, `profile`, kind-appropriate `minimumAvailability`/`numbering`, selected seasons summary for TV), submitting through `POST /api/v1/requests` so every Discover add is tracked in `/requests` and `RequestNotices`.
  - Centralized operator eligibility in `useTitleRequest()` consumed by `TitleAction`, `QuickInspect`, `SeasonGuide`, `SeasonRequestBar`, and `TitleStage`.
  - Zero calls to `/api/v1/library/resolve` or `/api/v1/requests/defaults` for Requesters; zero `/api/v1/requests/defaults` calls for Viewers.

- [ ] **Step 1: Write failing tests for `AddRequestModal`, all operator states, mixed valid/refused TV seasons, pending/error after season selection, Viewer, and Requester**

Cover on BOTH `RequestTitlePage` and `QuickInspect` (plus `add-request-modal.test.tsx`):
- Admin & Editor on new title with defaults set: clicking `Add movie` / `Add 2 seasons` opens `AddRequestModal` pre-filled with host defaults; confirming submits `POST /api/v1/requests` with selected/overridden `root_folder`, `profile`, `minimum_availability`/`numbering` and records a tracked request; works identically for Editor (reads `GET /api/v1/requests/defaults` without `settings.manage`).
- Admin & Editor on new title with defaults UNSET (`set_up: false`): shows explicit prompt to set **Default add destinations** (Admin gets link to `/settings/general#requests`, Editor gets admin hint; no Add button, no contradictory season checkboxes or `SeasonRequestBar`).
- State 1 (`503` error or `addable: false` [`removing`, `ambiguous`, `unbridged`, `refused`]): disables `Add` and `SeasonRequestBar` (even if a season was selected before an error/refetch transition!), shows retry button on `503`.
- Held 0-file title (`holding === null`): shows `Open in Library` (`/library/$owner/$key`) + non-contradictory `TitleStage` badge, submits direct one-click `Add` / season-add WITHOUT opening `AddRequestModal` (even when `set_up: false`!), disables individually refused seasons (`refused_parts`), and suppresses duplicate `Add` on already-requested parts.
- Fully available (`soFar: false`): shows `Open in Library` beside `Available`.
- Viewer: sees `Open in Library` + live status badge on 0-file held and available titles, ZERO `Add`/`Remove` buttons, ZERO `/api/v1/requests/defaults` calls.
- Requester: keeps one-click `Request` (never sees `AddRequestModal`), ZERO `/api/v1/library/resolve` or `/api/v1/requests/defaults` calls.

- [ ] **Step 2: Run Vitest to verify RED**

Run: `cd frontend && ./node_modules/.bin/vp test run --testTimeout=15000 src/features/requests/add-request-modal.test.tsx src/features/requests/request-title-page.test.tsx src/features/requests/quick-inspect.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `AddRequestModal`, centralized eligibility, 5-state action matrix, and i18n keys**

- Create `frontend/src/features/requests/add-request-modal.tsx` and update `title-request.tsx`, `use-season-choice.ts`, `title-action.tsx`, `season-guide.tsx`, `title-stage.tsx`, `request-status.tsx`, `quick-inspect.tsx`, `request-title-page.tsx`, and `message-manifest.ts` (+ Lingui extract & compile).
- Keep all `usePermission` and `useQuery` hooks strictly unconditional.

- [ ] **Step 4: Run Vitest and `vp check`**

Run: `cd frontend && ./node_modules/.bin/vp test run --testTimeout=15000 src/features/requests/ src/i18n/ && ./node_modules/.bin/vp check`
Expected: PASS, zero errors.

- [ ] **Step 5: Commit Task 3**

```bash
git add frontend/src/features/requests/ frontend/src/i18n/
git commit -m "feat(discover): add compact Add modal with request overrides and centralized operator intake states"
```

---

### Task 4: Chunked Live Operator Overlays on `CandidateGrid` (`DiscoveryCard`) & `DiscoverySpotlight` (`POST /api/v1/library/resolve/batch`)

**Files:**
- Create: `frontend/src/features/requests/use-operator-overlay.ts` (unconditional `useQueries` over ≤50-item chunks of `libraryResolveBatchQuery`, gated on `usePermission('library.read')`, returning `ReadonlyMap<string, OperatorTarget>`)
- Modify: `frontend/src/features/requests/candidate-grid.tsx` (pass matched `operatorTarget` to each `DiscoveryCard`)
- Modify: `frontend/src/features/requests/discovery-card.tsx` (accept optional `operatorTarget` and pass to `TitleStateBadge`)
- Modify: `frontend/src/features/requests/discovery-spotlight.tsx` (wire `useOperatorOverlay` for spotlight slide candidates — zero title-detail calls! — into `TitleStateBadge`)
- Modify: `frontend/src/features/requests/discovery-feed.tsx` & `frontend/src/features/requests/my-requests-page.tsx` (wire `useOperatorOverlay` across ALL loaded feed pages and search results into `CandidateGrid`)
- Modify: `frontend/src/features/requests/request-status.tsx` (render operator target states cleanly in `TitleStateBadge` alongside `holding` and `requestStatus`)
- Test: `frontend/src/features/requests/my-requests-page.test.tsx`

**Interfaces:**
- Consumes: `libraryResolveBatchQuery`, `libraryResolveKey`, `OperatorTarget` (Task 2).
- Produces:
  - `useOperatorOverlay(candidates)` splitting into deterministic ≤50-item chunks via unconditional `useQueries`, returning `ReadonlyMap<string, OperatorTarget>` with ZERO calls for Requesters.
  - Live operator badges on both `CandidateGrid` (`DiscoveryCard`, including >50th loaded items) and `DiscoverySpotlight` slides, refreshed automatically via SSE `['library-resolve']` invalidation.

- [ ] **Step 1: Write failing tests for chunked multi-page `CandidateGrid` overlays, `DiscoverySpotlight` overlays, and Requester zero-call boundary**

In `frontend/src/features/requests/my-requests-page.test.tsx`:
- Admin/Editor/Viewer on `/discover` with >50 loaded candidates fires chunked `POST /api/v1/library/resolve/batch` requests (each ≤50 items) and overlays `Monitored` / `Searching` / `Downloading` / `Removing` / `In library` on both early and >50th `DiscoveryCard` items AND on `DiscoverySpotlight` slides even when `holding === null` and `requestStatus === null` (with zero title-detail fetches).
- Requester on `/discover` fires ZERO `POST /api/v1/library/resolve/batch` requests.

- [ ] **Step 2: Run Vitest to verify RED**

Run: `cd frontend && ./node_modules/.bin/vp test run --testTimeout=15000 src/features/requests/my-requests-page.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `useOperatorOverlay` and wire into `CandidateGrid`, `DiscoveryCard`, `DiscoverySpotlight`, `DiscoveryFeed`, and `MyRequestsPage`**

- [ ] **Step 4: Run Vitest and `vp check`**

Run: `cd frontend && ./node_modules/.bin/vp test run --testTimeout=15000 src/features/requests/ && ./node_modules/.bin/vp check`
Expected: PASS, zero errors.

- [ ] **Step 5: Commit Task 4**

```bash
git add frontend/src/features/requests/
git commit -m "feat(discover): overlay live operator library status on Discover cards and spotlight via chunked batch resolve"
```

---

### Task 5: Extract Shared `add-form.tsx`, Retire `/add` from Sidebar, Redirect `/add` → `/discover` & Update Remaining `/add` Callers

**Files:**
- Create: `frontend/src/features/add-form.tsx` (extracted `AddForm`, `useSearchAdded`, `AddOutcome`, `Outcome`, `CandidateCredits`, `CandidateExternalLink`, `candidateExternalLink`, `AddSearchForm`, `AddResults` — preserving Import's `withoutSearch` prop)
- Modify: `frontend/src/features/import-add.tsx`, `frontend/src/shell/command-palette.tsx`, `frontend/src/features/requests/quick-inspect.tsx` (import from `./add-form` / `../add-form`)
- Modify: `frontend/src/shell/navigation.ts` (remove `Add` from `navigationSections` and `OperatorRoute`)
- Modify: `frontend/src/routes/add.tsx` (convert into `beforeLoad` `replace: true` redirect to `/discover` preserving `kind` and `query`, with `staticData: { permission: 'discover.browse' }` and NO `requester: true` so `closeToRequesters` keeps `/add` returning `404` for Requesters!)
- Delete: `frontend/src/routes/add.lazy.tsx`, `frontend/src/features/add-page.tsx`
- Migrate tests: move valuable `AddForm`/`AddSearchForm`/`AddResults`/`CandidateCredits`/`CandidateExternalLink`/`Outcome` tests from `frontend/src/features/add-page.test.tsx` into `frontend/src/features/add-form.test.tsx` (delete obsolete `add-page.test.tsx`) and update `frontend/src/features/media-kind-switch.test.tsx`.
- Modify: `frontend/src/features/empty-library.tsx`, `frontend/src/features/library-page.tsx`, `frontend/src/shell/command-palette.tsx` (fallback search opens `/discover?query=…`, keeping in-palette cross-kind search and `AddForm` modal intact!), `frontend/src/i18n/message-manifest.ts` (update stale palette copy around lines 741–744 + Lingui extract & compile), `frontend/src/routing/state.ts`, `frontend/src/test/render.tsx`.
- Regenerate: `frontend/src/routeTree.gen.ts` (`vp build`)
- Test: `frontend/src/features/add-form.test.tsx`, `frontend/src/routes/-discover-redirects.test.tsx`, `frontend/src/shell/{app-shell,command-palette,command-match}.test.tsx`, `frontend/src/features/{empty-library,library-page,import-page,media-kind-switch}.test.tsx`, `frontend/src/routes/{-home-route,-remembered-route,-requester-access}.test.tsx`

**Interfaces:**
- Consumes: Task 3 (Admin + Editor intake parity on `/discover`).
- Produces:
  - `frontend/src/features/add-form.tsx` cleanly serving Import (`withoutSearch`) and Command Palette (`AddForm` + `CandidateCredits` + `CandidateExternalLink` + `useSearchAdded` + `Outcome`).
  - `Add` removed from `AppShell` sidebar navigation.
  - `/add?kind=<kind>&query=<q>`, `/add?query=<q>`, and `/add` redirect (`replace: true`) to `/discover` for Admins/Editors/Viewers; Requesters hitting `/add` continue receiving `404`.
  - `EmptyLibrary`, `LibraryPage` empty-tab CTA, and `ShellCommandPalette` fallback search target `/discover`.

- [ ] **Step 1: Write failing tests for `/add` redirect, Requester `/add` 404, sidebar removal, and updated CTAs**

- In `frontend/src/routes/-discover-redirects.test.tsx`: `/add?kind=series&query=severance`, `/add?query=dune`, and bare `/add` redirect (`replace`) to `/discover` preserving params for Admin, Editor, Viewer; Requester hitting `/add` gets `Not found`.
- In `frontend/src/shell/app-shell.test.tsx`: sidebar omits `Add` link and keeps `Discover` footer switch.
- In `frontend/src/shell/command-palette.test.tsx`: fallback search navigates to `/discover?query=…`, while in-palette cross-kind search and `AddForm` quick-add modal continue working unchanged.
- In `frontend/src/features/library-page.test.tsx`: empty-library and empty-tab CTAs link to `/discover`.

- [ ] **Step 2: Run Vitest to verify RED**

Run: `cd frontend && ./node_modules/.bin/vp test run --testTimeout=15000 src/routes/-discover-redirects.test.tsx src/shell/app-shell.test.tsx src/shell/command-palette.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Extract `add-form.tsx`, retire `/add`, update callers & palette copy, migrate tests, compile i18n, and regenerate `routeTree.gen.ts`**

- [ ] **Step 4: Run full frontend Vitest suite and `vp check`**

Run: `cd frontend && ./node_modules/.bin/vp check && ./node_modules/.bin/vp build && ./node_modules/.bin/vp test run --testTimeout=15000`
Expected: PASS, 100% green across all frontend test files!

- [ ] **Step 5: Commit Task 5**

```bash
git add frontend/
git commit -m "feat(ui): extract shared add-form, retire /add sidebar entry, and redirect /add to /discover"
```

---

### Task 6: Update `DESIGN.md`, `PLAN.md`, ADR-0094, Docs, Changelog, All Web-Verify Specs, Guard Mutation Check & Browser Verification

**Files:**
- Modify: `DESIGN.md` (document two-surface Frontend `/discover` + `/requests` vs Manage console model, single-kind Library underline tabs, `1:1` square covers, domain-grouped Quality settings, compact Add modal on Discover, and retirement of `/add`)
- Modify: `PLAN.md` (update product identity sentence for unified household media management with optional media shelves and Frontend/Backend surfaces)
- Modify: `docs/adr/0094-requester-role.md` (clarify operator-only request overrides, `GET /api/v1/requests/defaults` for `LibraryManage`, and held-title-without-defaults exception while Requesters stay defaults-required and library-free)
- Modify: `docs/cli.md` (document `solarr library resolve`), `docs/setup.md`, `docs/ui-verification.md`
- Create: `docs/changelog/slice-3-discover-unified-intake.md`
- Modify: `tools/ui_map.mjs` (lines 105–107 stale `/add` references)
- Modify: `docker/web-verify/specs/journeys.mjs` (lines 315–333), `docker/web-verify/specs/quality.mjs` (lines 319–344), `docker/web-verify/specs/audiobooks.mjs` (lines 247, 380–415 — run audiobook command-palette check from Manage `/library` because `requests-shell.tsx:144-145` excludes the palette!), `docker/web-verify/specs/run.mjs` (lines 80, 805, 881, 913, 1124), `docker/web-verify/specs/requester.mjs` (preserve line 717 Requester `/add` 404 check; verify operator compact Add modal + `Open in Library` on `/discover`)

- [ ] **Step 1: Update `DESIGN.md`, `PLAN.md`, ADR-0094, `docs/{cli,setup,ui-verification}.md`, `tools/ui_map.mjs`, and create Slice 3 changelog fragment**

- Keep `CHANGELOG.md` untouched; follow `docs/changelog/README.md`.

- [ ] **Step 2: Rewrite all 5 affected `docker/web-verify/specs/*.mjs` files and verify labels**

- Run `.venv/bin/python tools/check_web_verify_labels.py`.

- [ ] **Step 3: Run guard mutation check, full backend & frontend verification, and Chromium browser verification (desktop + phone)**

- **Guard mutation check (`docs/development.md:180`, in a scratch copy):**
  1. Disable `LibraryRead` on `GET /api/v1/library/resolve` → verify Requester `403` test fails.
  2. Disable `LibraryRead` on `POST /api/v1/library/resolve/batch` → verify Requester `403` test fails.
  3. Disable Requester override refusal on `POST /api/v1/requests` → verify Requester `403` override test fails.
  4. Disable `LibraryManage` on `GET /api/v1/requests/defaults` → verify Requester/Viewer `403` test fails.
  5. Disable `requests.own` defaults check before `find_held()` in `RequestService._record` → verify Requester `not_set_up` held-target test fails.
- **Backend & contracts:**
  `.venv/bin/ruff check && .venv/bin/ruff format --check && .venv/bin/ty check && .venv/bin/python tools/export_native_openapi.py --check && .venv/bin/python tools/check_frontend_generated.py && .venv/bin/python tools/generate_python_sdk.py --check && .venv/bin/python tools/check_frontend_artifact.py && .venv/bin/python tools/check_web_verify_labels.py && .venv/bin/pytest -n0 -m reads_docs && .venv/bin/pytest tests/test_library_resolve.py tests/test_title_requests.py tests/test_request_routes.py tests/test_request_switch.py tests/test_accounts.py tests/test_architecture.py tests/test_native_contract.py tests/test_cli_sync.py tests/test_cli_operations.py -q`
- **Frontend:**
  `cd frontend && ./node_modules/.bin/vp check && ./node_modules/.bin/vp build && ./node_modules/.bin/vp test run --testTimeout=15000`
- **Browser (`tools/ui_verify.py`, Chromium, `BypassSandbox: true`, one run at a time):**
  - Run desktop (`1440×900`) and phone (`390×844`) checks covering `journeys`, `quality`, `audiobooks`, `requests`, `request-title`, `requester-library-link`, `requests-admin`, `requests-off`, and `role-access` (`admin`, `editor`, `viewer`, `requester`), plus `phone320x568`.
  - Inspect screenshots via `read_file` and copy key desktop (`1440×900`) and phone (`390×844`) PNGs (showing `/discover` with live operator badges, compact Add modal pre-filled with defaults, `Open in Library` on held titles, and Manage `/library` sidebar with `/add` retired) into scratch so they are **attached directly to the Slice 3 PR**!

- [ ] **Step 4: Commit docs, changelog, `ui_map.mjs`, and web-verify updates**

```bash
git add DESIGN.md PLAN.md docs/ tools/ui_map.mjs docker/web-verify/
git commit -m "docs: update DESIGN/PLAN, add Slice 3 changelog, and align web-verify specs for unified Discover intake"
```
