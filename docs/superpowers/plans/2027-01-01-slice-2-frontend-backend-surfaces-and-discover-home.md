# Slice 2 — Frontend/Backend Surface Split & `/discover` Home Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Promote `/discover` to Solarr's sleek daily-driver Frontend (always available to Admins, Editors, and Viewers without enabling household Requester accounts), give `/requests` its own URL-filtered status list (`?status=`, `?media=`, `?q=`), add a symmetric `Manage` ↔ `Discover` shell switch (dropping the `[Requests]` pill and teleporting Admin sidebar link), and default `/` to `/discover` once host setup is complete via a preferences `version: 2` upgrade path.

**Architecture:** Introduce `discover.browse` so read-only discovery is cleanly decoupled from `requests.view` (all-user household management) and `requests.own` (Requester-only marker); scope `requests.enabled` (`requests_off`) strictly to Requesters at both route guard (reusing the endpoint's resolved `Principal` without touching `access_of()`) and transactional service layers; bump account preferences to `version: 2` (`v1 → v2` upgrade mapping `requests → discover` and adding explicit `library`); add a local, failure-isolated `setup_complete` boolean to `SessionResponse`; and introduce canonical `/discover/*` + `/requests` routes with non-colliding `?media=` list filters, backward-compatible `replace` redirects, multi-hop parent + root-origin navigation, and always-visible **Default add destinations** in Settings → General. Retain `/add` intact throughout Slice 2 until Slice 3 folds `AddForm` into `/discover`.

**Tech Stack:** Python 3.12+ (FastAPI, Pydantic, pytest, `ty`, `ruff`), React 19 + TypeScript (TanStack Router, TanStack Query, React Aria, Lingui i18n, Tailwind CSS v4, Vite+ / Vitest), OpenAPI/TS/Python SDK codegen.

**Spec:** `docs/superpowers/specs/2027-01-01-frontend-backend-surfaces-and-media-tabs-design.md` (Slice 2 + Permission Matrix)

## Global Constraints

- Dependency direction: app → parser, never parser → app.
- No `if is_tv:` / `if is_audiobook:` conditionals in core engine code.
- Any `/api/v1` contract change regenerates `src/solarr/openapi.json`, `frontend/src/api/generated/*`, and `packages/sdk-python/*` (`tools/export_native_openapi.py`, `tools/generate_python_sdk.py`, `openapi-ts`), and passes `test_cli_sync.py` + `test_cli_operations.py`.
- Requester privacy boundary (ADR-0094): `requests.own` remains exclusive to `requester`; Requester-accessible responses never reveal library targets, paths, folders, profiles, or other users' requests; exhaustive security tests stay green.
- External sign-in (ADR-0101): External Admins are forbidden by DB/auth invariant; switching **Household requests** (`requests.enabled`) off stops automatic Requester creation and blocks Requester accounts (existing Requesters keep their session and see `RequestsOffPage`), while linked external Editors and Viewers retain external sign-in unchanged.
- Preferences versioning (ADR-0062): Changing the meaning of `start_page: null` bumps `PREFERENCES_VERSION` from `1` to `2` with an explicit `v1 → v2` upgrade path in `solarr.accounts.preferences` that never resets an account's existing preferences.
- Retain `/add` in Admin navigation and routes throughout Slice 2 (retired only in Slice 3 after Editor + Admin intake parity). Complete operator title resolution and **Open in Library** on Discover title pages also belong to Slice 3 (Slice 2 keeps a secondary Library link on Admin `/requests` rows where `owner`/`key` is already present).
- Design system & WCAG 2.2 AA (`DESIGN.md`): Preserve `--shell-bar-h` CSS variable publishing, prerender/hydration discipline in `__root.tsx`, and responsive validation at `320x568`, `390x844`, `768x1024`, `1024x768`, and `1440x900`.
- Strict `ty` typing from the first line; never call React hooks (`usePermission`) conditionally.

## Review Focus

- **Viewer with historical requests (movie + TV seasons) from a prior Requester role:** Must browse `/discover` with holdings and episodes intact (`title.requestable` kept separate from `can_request: false`), must NOT see Submit or Remove controls anywhere (`TitleAction`, `SeasonGuide`, `RequestList`), must NOT see the `/requests` nav tab or fire `/mine` or `/all` calls (including on empty/failed remaining reads), and must receive `403` on submit, `/mine`, `/requests`, `/calendar`, and `DELETE`. Requesters who lost a kind allowance must STILL be able to remove their own historical requests. *(Pinned in Tasks 1 & 6.)*
- **Transactional Requester switch-off race + `access_of()` integrity:** Reusing the endpoint's resolved `Principal` in `_RequestsRoute` must leave `access_of()` permission introspection intact; turning `requests.enabled` off mid-request must still refuse Requesters inside the write transaction (`403 requests_off`), while Admin/Editor/API-key actions succeed cleanly and linked external Editors/Viewers retain sign-in (`tests/test_external_auth.py`). *(Pinned in Tasks 1 & 2.)*
- **Preferences `v1 → v2` read + write + malformed-document coverage:** Stored v1 docs (with `start_page: "requests"`, `library.views_by_kind`, `notices.muted`, `display`, explicit `[]`) must upgrade transparently on read AND persist as `version: 2` on an unrelated PATCH; malformed `shell`, missing sections, future `version: 3`, and Requester `pages.add` redaction must all behave safely. *(Pinned in Task 3.)*
- **Non-colliding `/requests` filters (`?status=`, `?media=`, `?q=`), redirect precedence & route-gate ordering:** Selecting Movies on `/requests` emits `?media=movie` (never colliding with legacy Discover `/requests?kind=movie`); `/requests?tab=requests&kind=movie&query=dune` normalizes to `/requests`; `/requests?kind=movie&query=dune` and `/requests/$kind/$namespace/$value` redirect to `/discover` even for Viewers (before list access denies bare `/requests`) on both hydrated pasted links and client navigations. *(Pinned in Task 4.)*
- **Multi-hop parent + root-origin navigation & fresh `setupComplete` redirect on `/`:** Walking `/requests?status=active&media=movie → Title A → Person P → Title B → Back` walks back cleanly through intermediate parents to `/requests?status=active&media=movie`; direct deep links fall back to `/discover`; completing or undoing any of the 5 setup steps refreshes `sessionQuery()` and `/` awaits a fresh session before automatic redirect (preserving unreachable-host handling). *(Pinned in Tasks 4 & 5.)*

---

## File Map

**Backend:**
- `src/solarr/accounts/service.py` — add `"discover.browse"` to `Permission` and `ROLE_PERMISSIONS` (`admin`, `editor`, `viewer`).
- `src/solarr/api/kernel.py` — define `DiscoverBrowse`, `RequestsSubmit`, `RequestsSelf`, `RequestsOwn`, `RequestsRemove`, `RequestsView`.
- `src/solarr/requests/service.py` — add `can_request: bool` on `Remaining`; change `_requester` → `_actor(token) -> Principal`; extend `_allowances` / `remove` for `library.manage` (Editors, own-only removal); scope `requests_off` checks in `request`, `remove`, and `_record` strictly to `requests.own` principals (resolving principal BEFORE checking switch in `remove`).
- `src/solarr/requests/browsing.py` — separate `_may_browse` / `_browseable_kinds` (all enabled kinds for `discover.browse` roles even without defaults) from `_may_request`; keep native metadata `requestable` distinct from submission permission so Viewers still see holdings and episodes; keep Requester defaults-required eligibility consistent while preserving historical-title access and disabled-kind exclusion.
- `src/solarr/api/requests/{models,payloads,routes}.py` — wire explicit role dependencies; add `can_request: bool = True` to `RemainingRequestsResponse`; inspect the endpoint's resolved `Principal` kwarg in `_when_requests_enabled` (without injecting `SignedIn` into FastAPI dependencies so `access_of()` is untouched!).
- `src/solarr/accounts/preferences.py` — bump `PREFERENCES_VERSION: Literal[2] = 2`, add `_upgrade_v1_to_v2`, update `StartPage = Literal["discover", "library", "wanted", "calendar", "queue"]`.
- `src/solarr/api/accounts/{models,payloads,routes}.py` — update both `Literal[1]` → `Literal[2]` in `routes.py` and `InterfacePreferencesResponse.version`; expose local, failure-isolated `setup_complete: bool` on `SessionResponse` (checking `InstanceStatus.instance.enabled`).
- `packages/cli/src/solarr_cli/commands.py` — update CLI help/descriptions where `request list`/`defaults` previously stated they fail while requests are off.
- `docs/adr/{0054,0062,0068,0094}-*.md`, `docs/setup.md`, `docs/cli.md`, `docs/ui-verification.md` — record amendments and updated docs.

**Generated contracts:**
- `src/solarr/openapi.json`, `frontend/src/api/generated/*`, `packages/sdk-python/*`, `frontend/src/routeTree.gen.ts`

**Frontend:**
- `frontend/src/api/{reads,queries,preferences,mutations}.ts`, `frontend/src/test/render.tsx` — map `canRequest`, `setupComplete`, `StartPage`; invalidate `sessionKey` on `useSaveProvider`, `useRemoveProvider`, `useAddRootFolder`, `useRemoveRootFolder`, `useSaveQualityProfile`, `useRemoveQualityProfile`, `useSwitchMediaKind`; stop `useSwitchRequests` from wiping operator defaults/request caches when toggling Household requests off; keep `showsRequests` backward-compatible while UI uses permissions directly.
- `frontend/src/routing/{requester-access,state}.ts` — update `closeToRequesters` admission so legacy `/requests` Discover redirects pass for Viewers while bare `/requests` stays closed; define `DiscoverSearch`, `RequestsListSearch` (`status`, `media`, `q`), and `HistoryState` (`origin` + `fromTitle` / `fromPerson` chain).
- `frontend/src/routes/discover.{index,index.lazy,$kind.$namespace.$value,$kind.$namespace.$value.lazy,people.$namespace.$value,people.$namespace.$value.lazy}.tsx` — canonical Discover, Title, and Person routes.
- `frontend/src/routes/requests.{index,index.lazy,$kind.$namespace.$value,people.$namespace.$value}.tsx` — Requests list route (`?status=`, `?media=`, `?q=`, normalizing `?tab=requests`, redirecting legacy `?tab=discover`/`?kind=`/`?query=`/`?feed=`/`?hideAvailable=` to `/discover`) and legacy title/person `replace` redirects.
- `frontend/src/routes/index.tsx`, `frontend/src/routes/__root.tsx` — await fresh session before automatic `/` landing (preserving unreachable-host handling); mount `<RequestNotices />` for operators regardless of `requestsEnabled`; render Frontend shell on `/discover`, `/discover/*`, `/requests`, and all Requester routes.
- `frontend/src/shell/{requests-shell.tsx,app-shell.tsx,navigation.ts,start-link.tsx}` — drop `[Requests]` pill, link brand to `/discover`, show `Discover` / `Requests` (Admin `all`, Editor `mine`, Requester `mine` when on; omitted for Viewer) / `Calendar` (Requester only), trailing `Manage` button; remove `Requests` from `navigationSections`, add footer `Discover` switch in `AppShell`, keep `AppShell` logo `operatorOnly`.
- `frontend/src/features/requests/{my-requests-page.tsx,my-requests-panel.tsx,all-requests-page.tsx,request-title-page.tsx,request-person-page.tsx,request-cells.tsx,title-action.tsx,title-request.tsx,season-guide.tsx,request-list.tsx,remove-request-action.tsx,quick-inspect.tsx,use-requests-view.ts}` — remove `WholeList` fallback from Discover, allow `discover.browse` roles to browse without defaults, gate `RemoveRequestAction` centrally on remove permission (separate from submit permission), preserve multi-hop parent + root origin links, keep `/requests` row links in Frontend (with optional secondary Library link for Admins).
- `frontend/src/features/general-page.tsx`, `frontend/src/features/interface-page.tsx`, `frontend/src/i18n/message-manifest.ts` (+ Lingui catalogs) — Household requests & always-visible Default add destinations; Preferences Automatic/Discover/Library start page.
- `docker/web-verify/specs/{requester,requester-fixture,journeys}.mjs` — align web-verify selectors with `/discover`, dropped `[Requests]` pill, `/requests` row navigation, always-visible defaults, and `Household requests` label.
- `docs/changelog/slice-2-discover-frontend-surface.md` — release changelog fragment.

---

### Task 1: Role Permissions (`discover.browse`), Explicit Route Dependencies & Browse vs Request Eligibility

**Files:**
- Modify: `src/solarr/accounts/service.py:68-95`
- Modify: `src/solarr/api/kernel.py:385-415`
- Modify: `src/solarr/requests/service.py:310-460`
- Modify: `src/solarr/requests/browsing.py` (`_allowed_kinds`, `_browseable_kinds`, `_target_kinds`, `_may_request`, `title`, `part_items`, `explore`, `person`, artwork)
- Modify: `src/solarr/api/requests/{models,payloads,routes}.py`
- Test: `tests/test_accounts.py`, `tests/test_request_routes.py`, `tests/test_requests_discovery_api.py`, `tests/test_request_exploration_api.py`, `tests/test_request_browsing.py`, `tests/test_title_requests.py`

**Interfaces:**
- Produces:
  - `Permission` includes `"discover.browse"` granted to `"admin"`, `"editor"`, `"viewer"` (`"requester"` stays strictly `{"requests.own"}`; `ADMIN_PERMISSIONS` includes `"discover.browse"`).
  - FastAPI dependencies in `src/solarr/api/kernel.py`:
    - `DiscoverBrowse`: `Access(any_of=("requests.own", "discover.browse"), users_only=True)`
    - `RequestsSubmit`: `Access(any_of=("requests.own", "library.manage", "requests.view"), users_only=True)`
    - `RequestsSelf`: `Access(any_of=("requests.own", "library.manage"), users_only=True)`
    - `RequestsOwn`: `Access("requests.own", users_only=True)` (calendar stays strictly Requester-only)
    - `RequestsRemove`: `Access(any_of=("requests.own", "library.manage", "requests.view"))`
    - `RequestsView`: `Access("requests.view")`
  - `Remaining(kind, set_up, weekly_limit, left, can_request: bool = True)` & `RemainingRequestsResponse.can_request: bool = True` (`cover_aspect` remains populated at the API route layer).

- [ ] **Step 1: Write failing tests for Viewer, Editor, Admin, and Requester permission matrix (and Viewer holdings/episodes)**

In `tests/test_accounts.py`, `tests/test_request_routes.py`, `tests/test_requests_discovery_api.py`:
- Update existing `ROLE_PERMISSIONS` assertion (`tests/test_accounts.py:1679`) for `"discover.browse"` on `admin`, `editor`, `viewer`, keeping `requester == {"requests.own"}`.
- Verify **Viewer** calls `GET /api/v1/requests/remaining` (all enabled kinds with `can_request: False`), `discover`, `search`, `titles/{kind}/...` (preserving `holding`, `parts`, and `part_items` episodes!), `explore`, `people/...`, and artwork routes, and receives `403` on `POST /api/v1/requests`, `GET /api/v1/requests/mine`, `GET /api/v1/requests`, `GET /api/v1/requests/calendar`, and `DELETE /api/v1/requests/{id}` (even for a historical movie/season request created before role change to Viewer).
- Verify **Editor** browses all enabled kinds (even with `set_up: False`), gets `can_request: True`, submits `POST /api/v1/requests` with no weekly limit, lists only own rows via `GET /api/v1/requests/mine`, deletes only own rows (`404` for another user's request), and gets `403` on `GET /api/v1/requests`, `GET /api/v1/requests/calendar`, and `GET/PUT /api/v1/requests/defaults`.
- Verify **Requester** still requires defaults (`set_up: True`) consistently across single-kind and multi-kind browse/search while retaining historical-title access (`tests/test_request_browsing.py:455`), disabled-kind exclusion, and exhaustive route security (blocked from every non-request route).

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_accounts.py tests/test_request_routes.py tests/test_requests_discovery_api.py -k "viewer or editor or discover_browse or role_permissions" -v`
Expected: FAIL (`403` for Viewer/Editor on browse routes, missing `discover.browse` / `can_request`).

- [ ] **Step 3: Implement `discover.browse`, explicit dependencies, and browse vs request eligibility**

- Add `"discover.browse"` to `Permission` and `ROLE_PERMISSIONS` in `src/solarr/accounts/service.py`.
- Add `DiscoverBrowse`, `RequestsSubmit`, `RequestsSelf`, `RequestsRemove` in `src/solarr/api/kernel.py`.
- Update `RequestService` (`src/solarr/requests/service.py`):
  - Add `can_request: bool = True` to `Remaining`.
  - Change `_requester(token)` to `_actor(token) -> Principal` returning the resolved `Principal` (requiring `principal.account is not None` and `requests.own | library.manage | requests.view`).
  - Update `_allowances(account)` to grant unlimited enabled-kind allowances to accounts whose role holds `requests.view` OR `library.manage` (Admins + Editors via `ROLE_PERMISSIONS`, never hardcoding role names).
  - Update `remaining(user_id)` so `discover.browse` roles receive all enabled kinds with `can_request = allows("requests.view") or allows("library.manage")` (`False` for Viewers), `weekly_limit=None`, `left=None`; `requester` keeps existing per-user allowances (`can_request=True`).
  - Update `remove()` so `requests.view` (or API key `allow_any`) removes any active request, while `requests.own` and `library.manage` remove ONLY their own (`user_id = principal.account.id`); Viewers are refused with `kind_not_allowed` / `403`.
- Update `RequestBrowser` (`src/solarr/requests/browsing.py`):
  - Separate `_may_browse(user_id, kind)` (all enabled kinds for `discover.browse` roles even when defaults are unset; allowed+set-up kinds for `requests.own`, preserving historical-title access when the caller has an existing request row) from `_may_request(user_id, kind)`.
  - Keep internal `is_requestable` / `title.requestable` strictly representing host metadata resolvability so Viewers continue receiving `holding` and `part_items` episodes!
  - Make Requester defaults-required behavior consistent across `_target_kinds` (both single-kind and multi-kind/`all`), `_allowed_kinds`, `_described`, artwork, and person credits.
- Wire `DiscoverBrowse`, `RequestsSubmit`, `RequestsSelf`, `RequestsOwn`, `RequestsRemove`, `RequestsView`, and `can_request` in `src/solarr/api/requests/{models,payloads,routes}.py`.

- [ ] **Step 4: Run tests, `ty`, and `ruff` to verify Task 1 passes**

Run: `.venv/bin/pytest tests/test_accounts.py tests/test_request_routes.py tests/test_requests_discovery_api.py tests/test_request_exploration_api.py tests/test_request_browsing.py tests/test_request_browsing_discovery.py tests/test_title_requests.py -q && .venv/bin/ty check && .venv/bin/ruff check`
Expected: PASS, zero `ty`/`ruff` errors.

- [ ] **Step 5: Commit Task 1**

```bash
git add src/solarr/accounts/service.py src/solarr/api/kernel.py src/solarr/requests/ src/solarr/api/requests/ tests/
git commit -m "feat(auth): separate discover.browse permission from household request admin"
```

---

### Task 2: Requester-Only `RequestSwitch` (`requests_off`) in Route Guard & Transaction + ADR-0101 & CLI Alignment

**Files:**
- Modify: `src/solarr/api/requests/routes.py` (`_when_requests_enabled`, `_RequestsRoute` — reusing the endpoint's resolved `Principal` without injecting a new `SignedIn` dependency!)
- Modify: `src/solarr/requests/service.py` (`request`, `remove`, `_record`)
- Modify: `packages/cli/src/solarr_cli/commands.py` (update help text where `request list`/`defaults` claimed failure while off)
- Test: `tests/test_request_switch.py`, `tests/test_external_auth.py`, `tests/test_cli_operations.py`

**Interfaces:**
- Consumes: `DiscoverBrowse`, `RequestsSubmit`, `RequestsSelf`, `RequestsRemove`, `RequestService._actor` from Task 1.
- Produces:
  - `_when_requests_enabled` inspects the endpoint's already-bound `Principal` parameter (no extra `SignedIn` FastAPI dependency, keeping `access_of(route)` 100% accurate and permission-before-switch ordering intact!) and raises `403 requests_off` ONLY when `principal.allows("requests.own")` and `not host.request_switch.enabled()`.
  - Inside `RequestService.request()`, `_record()`, and `remove()`, principal resolution happens BEFORE checking `self._enabled()`, and `requests_off` is raised ONLY when `principal.allows("requests.own")` and `not self._enabled()` — preserving the transactional switch-off race test for Requesters and API-key deletion/reads for Admins.

- [ ] **Step 1: Write failing tests for solo-operator access while off, `access_of()` integrity, Requester transactional race, ADR-0101 external Editors/Viewers, and CLI operations**

- In `tests/test_request_switch.py`:
  - Update the switch sweep (`line 119`): Admin, Editor, Viewer, and API key succeed on all permitted `/api/v1/requests/*` endpoints (including `discover`, `search`, `titles`, `defaults`, `remaining`, `POST /api/v1/requests`, `mine`, `GET /api/v1/requests`, `DELETE /api/v1/requests/{id}`) while `requests.enabled` is `False`.
  - Keep/assert Requester `403 requests_off` on every `/api/v1/requests/*` route AND mid-resolution transactional switch-off race!
  - Assert `access_of(route)` on every `/api/v1/requests/*` route still reports its specific permission requirement (never masked by a generic `SignedIn` dependency).
- In `tests/test_external_auth.py`:
  - Verify when `requests.enabled` is `False`, automatic external Requester creation is blocked, existing linked external Requesters keep their session (blocked by `requests_off`), and already-linked external **Editors and Viewers** sign in normally (ADR-0101; note external Admins are forbidden).
- In `tests/test_cli_operations.py` (lines ~2100 and ~2223):
  - Update API-key `request list` and `request defaults` assertions to expect success (not `403 requests_off`) while Household requests is off.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_request_switch.py tests/test_external_auth.py tests/test_cli_operations.py -k "request or external" -v`
Expected: FAIL (`403 requests_off` returned for Admin/Editor/Viewer/API key).

- [ ] **Step 3: Implement principal-aware `_when_requests_enabled` and transactional Requester-only `RequestSwitch` checks**

- In `src/solarr/api/requests/routes.py`: refactor `_when_requests_enabled` so the wrapper finds the `Principal` argument in `kwargs` (resolved by the route's own `DiscoverBrowse`/`RequestsSubmit`/`RequestsSelf`/`RequestsOwn`/`RequestsRemove`/`RequestsView`/`SettingsManage` dependency) and checks `if isinstance(principal, Principal) and principal.allows("requests.own") and not host.request_switch.enabled(): raise _requests_off()` — adding ZERO extra `Principal` dependency to the route signature!
- In `src/solarr/requests/service.py`:
  - In `request()`: resolve `principal = self._actor(token)` first; raise `RequestRefused("requests_off", ...)` only when `principal.allows("requests.own") and not self._enabled()`.
  - In `_record()`: re-resolve `principal = self._actor(token)` inside the write transaction; raise `RequestRefused("requests_off", ...)` only when `principal.allows("requests.own") and not self._enabled()`.
  - In `remove()`: inside `_remove()`, resolve `principal` (or `allow_any` API key) FIRST; raise `RequestRefused("requests_off", ...)` only when `principal is not None and principal.allows("requests.own") and not self._enabled()`.
- Update CLI help text in `packages/cli/src/solarr_cli/commands.py` if it states `request list` / `request defaults` fail while requests are off.

- [ ] **Step 4: Run tests, `ty`, and `ruff` to verify Task 2 passes**

Run: `.venv/bin/pytest tests/test_request_switch.py tests/test_external_auth.py tests/test_cli_operations.py tests/test_request_routes.py tests/test_accounts.py -q && .venv/bin/ty check && .venv/bin/ruff check`
Expected: PASS, zero errors.

- [ ] **Step 5: Commit Task 2**

```bash
git add src/solarr/api/requests/routes.py src/solarr/requests/service.py packages/cli/ tests/
git commit -m "feat(requests): scope requests_off gate to Requesters only"
```

---

### Task 3: Preferences `version: 2` (`v1 → v2` Upgrade), Host-Owned `setup_complete`, Contract Regeneration & Minimal TS StartPage Alignment

**Files:**
- Modify: `src/solarr/accounts/preferences.py` (`PREFERENCES_VERSION: Literal[2] = 2`, `StartPage`, `_upgrade_document`)
- Modify: `src/solarr/api/accounts/models.py` (`SessionResponse.setup_complete`, `InterfacePreferencesResponse.version`, `StartPage`)
- Modify: `src/solarr/api/accounts/payloads.py` (`session_payload` computing local, failure-isolated `setup_complete` using `InstanceStatus.instance.enabled`)
- Modify: `src/solarr/api/accounts/routes.py` (update both `Literal[1]` → `Literal[2]` on preference document/patch models)
- Regenerate: `src/solarr/openapi.json`, `frontend/src/api/generated/*`, `packages/sdk-python/*`
- Minimal TS consumer alignment (so `vp check` stays green at Task 3!): `frontend/src/api/{reads,queries}.ts`, `frontend/src/shell/start-link.tsx`, `frontend/src/routes/index.tsx`, `frontend/src/features/interface-page.tsx`, `frontend/src/test/render.tsx`
- Test: `tests/test_interface_preferences.py`, `tests/test_accounts.py`, `tests/test_native_contract.py`, `tests/test_cli_sync.py`

**Interfaces:**
- Produces:
  - `PREFERENCES_VERSION: Literal[2] = 2`; `StartPage = Literal["discover", "library", "wanted", "calendar", "queue"]`.
  - `_upgrade_document(raw)` upgrades stored `version: 1` JSON to `version: 2` (`shell.start_page == "requests"` → `"discover"`, `null` → `null`, preserving all `library.views`, `library.views_by_kind`, `notices.muted`, `pages`, `display` verbatim; explicit `[]` preserved; unknown future `version: 3` or malformed sections read tolerantly as defaults). Any unrelated `PATCH /api/v1/session/preferences` against a stored v1 doc persists it as `version: 2`!
  - `SessionResponse.setup_complete: bool` (local 5-step readiness: enabled `metadata-provider`, `root_folders`, at least one `quality_profile` per enabled `quality_domain`, enabled `indexer`, enabled `download-client` — checking `InstanceStatus.instance.enabled`, zero outbound calls, failure-isolated returning `False`, strictly separate from `setup_required`, `False` when unauthenticated or lacking `library.read`).
  - `SessionResponse.shows_requests` retains its legacy boolean meaning (`requests_on and principal.allows("requests.view")`) for backward compatibility with older clients.

- [ ] **Step 1: Write failing tests for preferences `v1 → v2` read/write/malformed coverage and `SessionResponse.setup_complete`**

In `tests/test_interface_preferences.py`:
- `test_v1_preferences_upgrade_on_read_and_persist_as_v2_on_unrelated_patch`: seed raw v1 JSON with `shell.start_page = "requests"`, `library.views_by_kind = {"audiobook": {"poster": {"facts": []}}}`, `notices.muted = ["grabbed"]`, `display.hour_cycle = "h23"`, and `pages.add.kinds`; read as admin (gets `version: 2`, `start_page: "discover"`, explicit `[]`, `notices.muted`), send an unrelated `PATCH {"display": {"date_style": "short"}}`, verify persisted DB row is now `version: 2` with all fields intact; verify Requester read still redacts `pages.add`.
- `test_v2_preferences_handle_explicit_library_malformed_shell_missing_sections_and_future_version_3`: test explicit `"library"` and `"discover"` and `null`, malformed `shell: "bad"`, missing sections, and `version: 3` tolerant fallback.

In `tests/test_accounts.py`:
- `test_session_setup_complete_tracks_five_step_readiness_undo_domain_toggle_and_failure_isolation`: verify `False` initially, `True` when all 5 essentials exist, returns to `False` when removing one or enabling Audiobooks without an audio profile, strictly independent of `setup_required`, `False` on Requester/unauthenticated sessions, and returns `False` without crashing if a local store raises.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_interface_preferences.py tests/test_accounts.py -k "v1_preferences or v2_preferences or setup_complete" -v`
Expected: FAIL (`PREFERENCES_VERSION == 1`, `start_page: "discover"` `422`, missing `setup_complete`).

- [ ] **Step 3: Implement `v1 → v2` upgrade, `setup_complete`, regenerate contracts, and keep frontend `vp check` green**

- Update `PREFERENCES_VERSION: Literal[2] = 2`, `StartPage`, and `_upgrade_document` in `src/solarr/accounts/preferences.py`; update both `Literal[1]` → `Literal[2]` in `src/solarr/api/accounts/routes.py` and `InterfacePreferencesResponse.version` in `models.py`.
- Implement `_setup_complete(host: Runtime) -> bool` in `src/solarr/api/accounts/payloads.py` reading local registries (`status.instance.enabled` on `provider_instances`, `root_folders`, `quality_profiles` per enabled `quality_domain`) wrapped in `try/except Exception` returning `False`.
- Regenerate OpenAPI, Python SDK, and frontend TS client:
  1. `.venv/bin/python tools/export_native_openapi.py`
  2. `.venv/bin/python tools/generate_python_sdk.py`
  3. `cd frontend && ./node_modules/.bin/openapi-ts -f hey-api.config.ts`
- Perform the minimal TS alignment for the updated generated `StartPage` (`'discover'` replacing `'requests'`), `RemainingRequests.canRequest`, and `Session.setupComplete` in `frontend/src/api/{reads,queries}.ts`, `start-link.tsx`, `routes/index.tsx`, `interface-page.tsx`, and `test/render.tsx` (temporarily mapping `'discover'` to `/requests` until Task 4 creates `/discover`) so `vp check` stays 100% green at Task 3!

- [ ] **Step 4: Run backend tests, contract checks, `ty`, `ruff`, and frontend `vp check`**

Run: `.venv/bin/pytest tests/test_interface_preferences.py tests/test_accounts.py tests/test_native_contract.py tests/test_cli_sync.py -q && .venv/bin/ty check && .venv/bin/ruff check && .venv/bin/python tools/export_native_openapi.py --check && .venv/bin/python tools/generate_python_sdk.py --check && .venv/bin/python tools/check_frontend_generated.py && (cd frontend && ./node_modules/.bin/vp check)`
Expected: PASS, zero errors.

- [ ] **Step 5: Commit Task 3**

```bash
git add src/solarr/accounts/preferences.py src/solarr/api/accounts/ src/solarr/openapi.json frontend/src/api/ frontend/src/shell/start-link.tsx frontend/src/routes/index.tsx frontend/src/features/interface-page.tsx frontend/src/test/render.tsx packages/sdk-python/ tests/
git commit -m "feat(preferences): bump preferences to v2 with v1 upgrade and expose setup_complete"
```

---

### Task 4: Canonical `/discover` & `/requests` Routes, Route Admission, Non-Colliding List Filters, Legacy Redirects & Multi-Hop Origin

**Files:**
- Modify: `frontend/src/routing/requester-access.ts` (`closeToRequesters` admission ordering for Viewer/Editor/Admin/Requester on `/discover` and `/requests` legacy redirects vs bare `/requests`)
- Modify: `frontend/src/routing/state.ts` (`DiscoverSearch`, `RequestsListSearch` using `{ status, media, q }`, `SurfaceOrigin`, parent chain in `HistoryState`)
- Create: `frontend/src/routes/discover.index.tsx`, `frontend/src/routes/discover.index.lazy.tsx`
- Create: `frontend/src/routes/discover.$kind.$namespace.$value.tsx`, `frontend/src/routes/discover.$kind.$namespace.$value.lazy.tsx`
- Create: `frontend/src/routes/discover.people.$namespace.$value.tsx`, `frontend/src/routes/discover.people.$namespace.$value.lazy.tsx`
- Modify: `frontend/src/routes/requests.index.tsx`, `frontend/src/routes/requests.index.lazy.tsx`
- Modify: `frontend/src/routes/requests.$kind.$namespace.$value.tsx`, `frontend/src/routes/requests.people.$namespace.$value.tsx` (remove obsolete `.lazy.tsx` files if pure redirects)
- Modify: `frontend/src/features/requests/{use-requests-view.ts,request-cells.tsx,request-title-page.tsx,request-person-page.tsx,my-requests-panel.tsx,all-requests-page.tsx,my-requests-page.tsx}`
- Regenerate: `frontend/src/routeTree.gen.ts`
- Test: `frontend/src/routes/-discover-redirects.test.tsx` (new), `frontend/src/routes/-requester-access.test.tsx`, `frontend/src/features/requests/{my-requests-page,request-title-page,request-person-page,all-requests-page}.test.tsx`

**Interfaces:**
- Consumes: `discover.browse` permission from Task 1 and regenerated TS client from Task 3.
- Produces:
  - Canonical routes:
    - `/discover` (`DiscoverSearch`: `{ kind, query, feed, hideAvailable }`, `staticData: { permission: 'discover.browse', requester: true }`)
    - `/discover/$kind/$namespace/$value` & `/discover/people/$namespace/$value` (`staticData: { permission: 'discover.browse', requester: true }`)
    - `/requests` (`RequestsListSearch`: `{ status, media, q }` — `media` is strictly list-only so `/requests?media=movie` NEVER collides with legacy Discover `/requests?kind=movie`!)
  - Legacy `replace: true` redirects (executed BEFORE list-role closure so Viewers following old Discover/title/person links land on `/discover` instead of 404!):
    - `/requests?tab=requests[&stale...]` → `/requests` (explicit `tab=requests` wins over stale Discover params; if caller is a Viewer, then closes to not-found).
    - `/requests?tab=discover` OR `/requests` carrying legacy Discover params (`kind`, `query`, `feed`, `hideAvailable`) without `tab=requests` → `/discover` preserving those Discover params!
    - `/requests/$kind/$namespace/$value` → `/discover/$kind/$namespace/$value`.
    - `/requests/people/$namespace/$value` → `/discover/people/$namespace/$value`.
  - Multi-hop navigation history (`HistoryState`): carries BOTH immediate parent (`fromTitle` / `fromPerson`) AND root surface `origin` (`{ to: '/discover'; search?: DiscoverSearch } | { to: '/requests'; search?: RequestsListSearch }`) propagated through every title ↔ person ↔ related-title hop so Back links step cleanly back through intermediate parents to `/requests?status=active&media=movie` (and direct deep links fall back to `/discover`).

- [ ] **Step 1: Write failing tests for route admission, non-colliding `?media=` filters, redirect precedence, and multi-hop origin**

In `frontend/src/routes/-discover-redirects.test.tsx` and `-requester-access.test.tsx`:
- `/requests?media=movie&status=active` stays on `/requests` (never redirects to `/discover`), survives reload, clearing filters, and Back navigation.
- `/requests?tab=requests&kind=movie&query=dune` normalizes (`replace`) to `/requests`.
- `/requests?tab=discover&kind=series` and `/requests?kind=movie&query=dune` redirect (`replace`) to `/discover` preserving params — including for **Viewers** (on both client navigation and hydrated pasted links!), while bare `/requests` remains closed (`404`) to Viewers.
- `/requests/movie/tmdb/123` and `/requests/people/tmdb/456` redirect (`replace`) to `/discover/movie/tmdb/123` and `/discover/people/tmdb/456` for Requesters, Admins, Editors, and Viewers.
- Clicking a title row in `AllRequests` (`/requests?status=active&media=movie`) opens `/discover/$kind/$namespace/$value` (keeping Admins in the Frontend surface; optional compact Library link stays available on held Admin rows), and walking `Title A → Person P → Title B → Back → Back → Back` steps through `Person P`, `Title A`, and back to `/requests?status=active&media=movie`; direct deep link falls back to `/discover`.

- [ ] **Step 2: Run Vitest to verify tests fail**

Run: `cd frontend && ./node_modules/.bin/vp test run src/routes/-discover-redirects.test.tsx src/routes/-requester-access.test.tsx`
Expected: FAIL (missing `/discover` routes, `?media=` list params, and Viewer redirect admission).

- [ ] **Step 3: Implement canonical `/discover/*` routes, `/requests` URL filters + redirects, route admission, and multi-hop origin**

- Update `frontend/src/routing/requester-access.ts`: allow `discover.browse` routes for non-Requesters regardless of `session.requestsEnabled`; keep `/requests/` admitting `discover.browse` only long enough for its `beforeLoad` to process legacy Discover redirects (`tab=discover` or `kind`/`query`/`feed`/`hideAvailable`), then throwing `notFound` inside `/requests/`'s `beforeLoad` when the caller lacks `requests.own | library.manage | requests.view` (i.e. Viewers visiting bare `/requests` or `/requests?status=...`).
- Create canonical `/discover/` (rendering Discover page without embedded `WholeList` fallback!), `/discover/$kind/$namespace/$value`, and `/discover/people/$namespace/$value` routes.
- Update `/requests/` to validate both canonical `{ status, media, q }` and legacy `{ tab, kind, query, feed, hideAvailable }`, normalize/redirect in `beforeLoad`, and render `AllRequests` (`requests.view`) or `MyRequests` (`library.manage` / `requests.own`) with URL-backed filters (`status`, `media`, `q`).
- Convert `/requests/$kind/$namespace/$value` and `/requests/people/$namespace/$value` into `beforeLoad` `redirect({ replace: true })` routes (`staticData: { permission: 'discover.browse', requester: true }`).
- Update `RequestTitleLink`, `RequestPersonLink`, `RequestTitlePage`, `RequestPersonPage`, `AllRequests`, `MyRequests`, and `useRequestsView` to target `/discover` and propagate both immediate parent (`fromTitle`/`fromPerson`) and root `origin` across hops (`AllRequests` keeps a secondary Library link when `owner`/`key` is present).
- Remove the embedded `<WholeList />` fallback from Discover (`my-requests-page.tsx:69, 238`) so empty/failed remaining reads never trigger `/mine` or `/all` for Viewers!
- Regenerate `frontend/src/routeTree.gen.ts`.

- [ ] **Step 4: Run Vitest and `vp check`**

Run: `cd frontend && ./node_modules/.bin/vp test run src/routes/-discover-redirects.test.tsx src/routes/-requester-access.test.tsx src/features/requests/ && ./node_modules/.bin/vp check`
Expected: PASS, zero lint/type errors.

- [ ] **Step 5: Commit Task 4**

```bash
git add frontend/src/routes/ frontend/src/routing/ frontend/src/features/requests/ frontend/src/routeTree.gen.ts
git commit -m "feat(ui): add /discover routes, non-colliding /requests filters, redirects, and multi-hop origin"
```

---

### Task 5: Frontend Shell (`Solarr`), Symmetric `Manage` ↔ `Discover` Switch, Admin Sidebar Cleanup, Fresh `/` Landing & Cache Policy

**Files:**
- Modify: `frontend/src/api/mutations.ts` (invalidate `sessionKey` on `useSaveProvider`, `useRemoveProvider`, `useAddRootFolder`, `useRemoveRootFolder`, `useSaveQualityProfile`, `useRemoveQualityProfile`, `useSwitchMediaKind`; update `useSwitchRequests` so toggling Household requests off does NOT clear operator request/defaults caches!)
- Modify: `frontend/src/routes/__root.tsx` (Frontend shell active on `/discover`, `/discover/*`, `/requests`, and all Requester routes; mount `<RequestNotices />` for Admins & Editors regardless of `requestsEnabled`, gating only Requesters on `requestsEnabled`)
- Modify: `frontend/src/routes/index.tsx` (await fresh session via `fetchQuery({ ...sessionQuery(), staleTime: 0 })` when resolving Automatic `/` landing while preserving unreachable-host behavior!)
- Modify: `frontend/src/shell/requests-shell.tsx` (drop `[Requests]` pill, link brand to `/discover`, `canShowNav` always true for `discover.browse` operators; `Discover` / `Requests` [Admin `all`, Editor `mine`, Requester `mine` when on; omitted for Viewer, zero list reads for Viewers!] / `Calendar` [Requesters only]; trailing `Manage` button)
- Modify: `frontend/src/shell/navigation.ts` & `frontend/src/shell/app-shell.tsx` (remove `Requests` from `navigationSections`, add footer `Discover` switch in sidebar + folded rail + mobile drawer for `discover.browse`, keep `AppShell` logo `operatorOnly`, keep `/add` in sidebar during Slice 2)
- Modify: `frontend/src/shell/start-link.tsx` (support `'discover'`, `null` Automatic using `setupComplete`, explicit `'library'`, `operatorOnly` always staying inside Manage)
- Modify: `frontend/src/features/interface-page.tsx` (start page selector: `Automatic`, `Discover`, `Library` [saves explicit `'library'`], `Wanted`, `Calendar`, `Downloads`)
- Modify: `frontend/src/i18n/message-manifest.ts` (+ Lingui compile)
- Test: `frontend/src/shell/{app-shell,requests-shell}.test.tsx`, `frontend/src/features/interface-page.test.tsx`, `frontend/src/routes/-home-route.test.tsx`

**Interfaces:**
- Consumes: `setupComplete`, `StartPage`, `/discover` & `/requests` routes from Tasks 1–4.
- Produces:
  - One consistent role-aware shell policy:
    - Brand: `Solarr` (no `[Requests]` pill) linking to `/discover`.
    - Nav & badge counts: Admin (`Discover`, `Requests` via `allRequestsQuery`), Editor (`Discover`, `Requests` via `myRequestsQuery`), Viewer (`Discover` only, ZERO list queries), Requester (`Discover`, `Requests` via `myRequestsQuery`, `Calendar` — gated on `requestsEnabled`, zero polling while off).
    - Symmetric switches: Frontend `Manage` button (`operatorOnly` → `/library`) ↔ Admin sidebar footer `Discover` link (`/discover`), `AppShell` logo `operatorOnly`.
  - Fresh automatic `/` landing + session invalidation after setup mutations.

- [ ] **Step 1: Write failing tests for shells, role-aware counts/notices, fresh `/` landing, setup mutation invalidation, and Preferences**

- `requests-shell.test.tsx`: no `[Requests]` pill; Admin polls `allRequestsQuery`, Editor polls `myRequestsQuery` (own count), Viewer hides `Requests` tab and makes ZERO `/mine` or `/requests` fetches, Requester disabled (`requestsEnabled: false`) hides nav and makes ZERO fetches; `Manage` button shown for Admin/Editor/Viewer and hidden for Requester.
- `app-shell.test.tsx`: `Requests` removed from sidebar; `Discover` link in sidebar footer (expanded + folded rail tooltip + mobile drawer); `AppShell` logo stays on `/library` (`operatorOnly`) even when start page is Automatic/Discover; `/add` stays visible during Slice 2.
- `-home-route.test.tsx`: `/` awaits fresh session (`setupComplete === false` → `/library`, `setupComplete === true` → `/discover`, explicit `startPage: 'library'` → `/library` even when `setupComplete === true`, unreachable host preserves error UI, account switch during navigation handled cleanly).
- `interface-page.test.tsx`: Start page offers `Automatic`, `Discover`, `Library` (sends `{ startPage: 'library' }`), `Wanted`, `Calendar`, `Downloads`.

- [ ] **Step 2: Run Vitest to verify tests fail**

Run: `cd frontend && ./node_modules/.bin/vp test run src/shell/requests-shell.test.tsx src/shell/app-shell.test.tsx src/features/interface-page.test.tsx src/routes/-home-route.test.tsx`
Expected: FAIL on new assertions.

- [ ] **Step 3: Implement shells, fresh `/` landing, cache invalidation, and Preferences**

- Update `frontend/src/api/mutations.ts` (`sessionKey` invalidation on setup mutations; stop `useSwitchRequests` from dropping operator defaults/request caches).
- Update `frontend/src/routes/__root.tsx`, `frontend/src/routes/index.tsx`, `frontend/src/shell/{requests-shell,app-shell,navigation,start-link}.tsx`, `frontend/src/features/interface-page.tsx`, and Lingui catalogs.

- [ ] **Step 4: Run Vitest and `vp check`**

Run: `cd frontend && ./node_modules/.bin/vp test run src/shell/ src/features/interface-page.test.tsx src/routes/-home-route.test.tsx && ./node_modules/.bin/vp check`
Expected: PASS, zero errors.

- [ ] **Step 5: Commit Task 5**

```bash
git add frontend/src/api/ frontend/src/routes/ frontend/src/shell/ frontend/src/features/interface-page* frontend/src/i18n/
git commit -m "feat(shell): promote /discover Frontend shell, add Manage/Discover switch, and automatic / landing"
```

---

### Task 6: Non-Requester Discover Browsing Without Defaults, Central Viewer Removal Gating & Settings → General Reframing

**Files:**
- Modify: `frontend/src/features/requests/{my-requests-page.tsx,use-requests-view.ts,title-action.tsx,title-request.tsx,season-guide.tsx,request-list.tsx,remove-request-action.tsx,quick-inspect.tsx,request-title-page.tsx}`
- Modify: `frontend/src/features/general-page.tsx`
- Modify: `frontend/src/i18n/message-manifest.ts` (+ compiled Lingui catalogs)
- Test: `frontend/src/features/requests/{my-requests-page,quick-inspect,request-title-page}.test.tsx`, `frontend/src/features/general-page.test.tsx`

**Interfaces:**
- Consumes: `RemainingRequests.canRequest`, `discover.browse` permission, and `requestsEnabled` from Tasks 1–5.
- Produces:
  - Admins, Editors, and Viewers browse and search `/discover` even when `setUp === false` (defaults unset) or `requestsEnabled === false`.
  - Centralized removal gating in `RemoveRequestAction` (calling `usePermission` hooks unconditionally, checking `requests.own | library.manage | requests.view` — separate from `canRequest` so Requesters who lost a kind allowance can still remove historical requests, while Viewers NEVER see a Remove button in `TitleAction`, `SeasonGuide`, or `RequestList`!).
  - Settings → General labels the toggle **Household requests** (accurate ADR-0101 copy for external Editors/Viewers vs automatic external Requesters) and ALWAYS renders **Default add destinations** (`RequestDefaultsPanel`) for `settings.manage` regardless of toggle state.

- [ ] **Step 1: Write failing tests for browsing without defaults, Viewer removal gating across movie + TV seasons, Requester historical removal, and always-visible Default add destinations**

- `my-requests-page.test.tsx`: Admin/Editor/Viewer browse Discover feeds & search when `set_up: false` and `requestsEnabled: false`; Requester still sees not-set-up notice when `set_up: false`; empty/failed remaining read for Viewer triggers ZERO `/mine` or `/requests` fetches.
- `request-title-page.test.tsx` & `quick-inspect.test.tsx`:
  - Former Requester turned **Viewer** (`canRequest: false`, no `requests.own`/`library.manage`/`requests.view`) sees holdings and episodes, and sees ZERO Request buttons and ZERO Remove buttons across BOTH a movie title and requested TV seasons in `SeasonGuide`!
  - **Requester** whose kind allowance was later revoked STILL sees Remove on their historical request row.
- `general-page.test.tsx`: Toggle reads **Household requests**; **Default add destinations** panel is always visible even when Household requests is switched off (and persists when toggled off without cache wipe!).

- [ ] **Step 2: Run Vitest to verify tests fail**

Run: `cd frontend && ./node_modules/.bin/vp test run src/features/requests/my-requests-page.test.tsx src/features/requests/request-title-page.test.tsx src/features/requests/quick-inspect.test.tsx src/features/general-page.test.tsx`
Expected: FAIL on new assertions.

- [ ] **Step 3: Implement browse-without-defaults, central Viewer removal gating, and Settings → General updates**

- Always call `usePermission(...)` hooks unconditionally (never inside `||` short-circuits!).
- In `my-requests-page.tsx` & `use-requests-view.ts`: allow `canBrowse = isBrowseOperator || activeEntry?.setUp === true` (keeping `scopeKey` active for operators browsing unset-default kinds, while Requesters keep `setUp === true`).
- In `remove-request-action.tsx`: gate rendering centrally on `canRemove = isRequester || canManageLibrary || canViewRequests` (returning `null` for Viewers across `TitleAction`, `SeasonGuide`, and `RequestList`!).
- In `title-action.tsx`, `title-request.tsx`, `quick-inspect.tsx`, `request-title-page.tsx`: gate submit actions on `canSubmit = canRemove && (kindRemaining?.canRequest ?? false)`.
- In `general-page.tsx` & `message-manifest.ts`: render `<RequestDefaultsPanel />` unconditionally for `settings.manage`; update labels to **Household requests** and **Default add destinations**; recompile Lingui catalogs.

- [ ] **Step 4: Run Vitest and `vp check`**

Run: `cd frontend && ./node_modules/.bin/vp test run src/features/requests/ src/features/general-page.test.tsx && ./node_modules/.bin/vp check`
Expected: PASS, zero errors.

- [ ] **Step 5: Commit Task 6**

```bash
git add frontend/src/features/requests/ frontend/src/features/general-page* frontend/src/i18n/
git commit -m "feat(discover): allow operator browsing without defaults, gate Viewer read-only, and always show add defaults"
```

---

### Task 7: ADR Amendments, Docs, Changelog, Web-Verify Specs, Guard Mutation Check & Browser Verification

**Files:**
- Modify: `docs/adr/0054-user-accounts-and-built-in-roles.md`, `docs/adr/0062-per-account-interface-preferences.md`, `docs/adr/0068-remembered-page-views.md`, `docs/adr/0094-requester-role.md`
- Modify: `docs/setup.md`, `docs/cli.md`, `docs/ui-verification.md`
- Modify: `docker/web-verify/specs/requester.mjs`, `docker/web-verify/specs/requester-fixture.mjs`, `docker/web-verify/specs/journeys.mjs`
- Create: `docs/changelog/slice-2-discover-frontend-surface.md`

- [ ] **Step 1: Add ADR amendments, update docs, and write Slice 2 changelog fragment**

- Append dated amendments to ADR-0054 (`discover.browse`), ADR-0062 (`version: 2` preferences upgrade), ADR-0068 (explicit `'library'` start page & automatic `/` landing), and ADR-0094 (Requester-only `requests_off` gate).
- Update `docs/setup.md`, `docs/cli.md`, and `docs/ui-verification.md` for `/discover`, bare `/requests`, Household requests, and Default add destinations.
- Create `docs/changelog/slice-2-discover-frontend-surface.md` (explicitly noting bare `/requests` now opens the requests list while `/discover` is the discovery home).

- [ ] **Step 2: Update `docker/web-verify/specs/{requester,requester-fixture,journeys}.mjs` and verify labels**

- Update selectors for `/discover` home, `/discover/$kind/...` detail URLs, dropped `[Requests]` pill, Admin row navigation staying in Frontend, always-visible Default add destinations, `Household requests` label, and Admin access while Household requests is off.
- Run `.venv/bin/python tools/check_web_verify_labels.py`.

- [ ] **Step 3: Run full verification, guard mutation check, and Chromium browser checks (desktop + phone)**

- Guard mutation check (`docs/development.md:180`): temporarily invert each new auth/ownership/transactional guard (Viewer submit/remove, Editor own-only remove, Requester transactional `requests_off`) one by one to verify the corresponding test fails, then revert.
- Backend: `.venv/bin/ruff check && .venv/bin/ruff format --check && .venv/bin/ty check` + OpenAPI/SDK/TS `--check` scripts + targeted pytest suites (`test_accounts.py`, `test_request_routes.py`, `test_request_switch.py`, `test_requests_discovery_api.py`, `test_request_exploration_api.py`, `test_request_browsing.py`, `test_request_browsing_discovery.py`, `test_title_requests.py`, `test_external_auth.py`, `test_interface_preferences.py`, `test_native_contract.py`, `test_cli_sync.py`, `test_cli_operations.py`, `test_frontend_host.py`).
- Frontend: `cd frontend && ./node_modules/.bin/vp check && ./node_modules/.bin/vp build && ./node_modules/.bin/vp test run` (all files passing!).
- Browser (`tools/ui_verify.py`, Chromium, `BypassSandbox: true`):
  - Run `requests`, `request-title`, `request-calendar`, `requester-library-link`, `requester-form`, `requests-admin`, `requests-off`, and role-specific `--check role-access` across `desktop` (`1440x900`) and `phone390x844` (plus `phone320x568` and tablet coverage note/check as available).
  - Inspect screenshots via `read_file` confirming clean `Solarr` header (no `[Requests]` pill), `Manage` ↔ `Discover` switch, `/discover`, `/requests`, and always-visible **Default add destinations** in Settings → General.
  - Retain desktop and phone screenshot paths so they are **attached directly to the Slice 2 PR**!

- [ ] **Step 4: Commit docs, changelog, and web-verify updates**

```bash
git add docs/ docker/web-verify/
git commit -m "docs: amend ADRs, add Slice 2 changelog, and update web-verify specs for /discover"
```
