# Frontend/Backend Surfaces, `/discover` Home, and Media-Kind Tabs Design

**Date:** 2027-01-01
**Status:** Ready for approval
**Supersedes / extends:**
- [Standalone Requests Shell Design](2026-12-31-requests-shell-design.md)
- [Discover Media-Type Tabs Design](2027-01-01-discover-media-kind-tabs-design.md)
- Amends [ADR-0054](../../adr/0054-user-accounts-and-built-in-roles.md) (`discover.browse` permission and Editor/Viewer Discover access)
- Amends [ADR-0062](../../adr/0062-per-account-interface-preferences.md) & [ADR-0068](../../adr/0068-remembered-page-views.md) (preferences `version: 2` upgrade path, explicit `'library'` start page, `null` = automatic landing, per-kind Library view overrides)
- Amends [ADR-0094](../../adr/0094-requester-role.md) (decoupling non-requester Frontend access from the Household Requests switch)

---

## Intent & Why

Solarr has two capabilities — built-in discovery/requests and optional audiobooks — that fit the host architecture cleanly, yet feel bolted-on in the UI because the product hasn't aligned its surfaces around how people actually use it:

1. **Inverted framing of Frontend vs Backend.** Most self-hosters want to configure indexers, download clients, root folders, and profiles once, leave the operator backend alone while everything runs smoothly, and spend daily life in a clean, sleek frontend to discover new titles, add/request them, and follow progress until players (Jellyfin, Audiobookshelf, etc.) pick up the files. Today Solarr frames the operator console (`AppShell`, `/library`) as *the* app, hides the daily-driver Frontend behind an off-by-default `Requests` beta switch with a `Solarr [Requests]` pill badge, teleports admins out of the sidebar when they click `Requests`, and splits title intake between `/add` and `/requests`.
2. **Mixed-media clutter in the Library.** Discover already proved that splitting `Movies | TV | Audiobooks` into individual underline tabs (`KindTabs`) removes almost all mixed-media UI complexity. The admin Library still mixes all enabled kinds into a single flat grid behind a dropdown, cropping `1:1` square audiobook covers into `2:3` poster boxes and hiding audiobook-native identity (author, narrator, duration) behind video-centric rows.

Reframing Solarr openly as **one host with two intentional surfaces** — a sleek daily-driver **Frontend** (`/discover`, `/requests`) and a calm back-office **Manage / Backend** (`/library`, ops, settings) — and carrying the per-media-kind tab pattern into Library and Quality settings resolves all three seams while keeping maintenance bounded.

---

## Goals, Non-Goals & Anti-Goals

### Goals
- Establish `/discover` as Solarr's sleek daily-driver Frontend (for solo operators and household Requesters alike), dropping the `[Requests]` brand badge.
- Separate Frontend browsing from household request administration: signed-in Admins, Editors, and Viewers can always browse `/discover` without turning on household Requester accounts; scope `requests.enabled` specifically to **Household requests** (Requester accounts, automatic external Requester creation, weekly limits).
- Give non-Requesters a clean, symmetric mode switch between **Frontend** (`Manage` button in top bar/drawer) and **Backend** (`Discover` link at the foot of the admin sidebar/drawer), removing the teleporting `Requests` item from the admin sidebar.
- Fold `/add` into `/discover` by giving `library.manage` roles (Admins and Editors) one-click `Add`, an **`Options…`** modal (`AddForm`), live progress visibility across every intake path (including cards on `/discover`), and an **`Open in Library`** shortcut for held titles; retire `/add` from the sidebar with a clean redirect once Editor + Admin parity is verified.
- Adopt Discover's `Movies | TV | Audiobooks` underline section tabs in **Library**, enabling `1:1` cover art and Author · Narrator · Duration facts on the Audiobooks tab, per-kind Library view preferences (`version: 2`), and kind-scoped filters/columns.
- Group Quality settings (**Profiles** by domain; **Custom Formats** into Video, Audio, and Shared) cleanly whenever Audiobooks is enabled.
- Update `DESIGN.md`, `PLAN.md`, and affected ADRs to reflect the unified Frontend + Backend + media-shelf product identity.

### Non-Goals
- Adding approval workflows, issue trackers, watchlist sync, or Audible-style browse feeds to Discover/Requests (Audiobooks remain search-only on Discover until real-world usage calls for more).
- Splitting operational streams (**Activity/Downloads, History, Blocklist, Wanted, Import, Calendar, Cleanup**) into per-media-kind pages — operationally, one combined stream with optional filters stays better.
- Changing Sonarr/Radarr compatibility APIs (`/sonarr/api/v3`, `/radarr/api/v3`).
- Relaxing the Requester privacy boundary established in ADR-0094 (Requester-accessible responses must never reveal library targets, paths, profiles, folders, or other users' requests).
- Building new audiobook acquisition or matching features.

### Anti-Goals
- Showing admin chrome (sidebar, command palette, live SSE indicator, `ActivityCenter`, `RemovalNotices`) inside the Frontend shell.
- Keeping two rival title-intake flows (`/add` vs `/discover`) competing in navigation after Slice 3.
- Granting `requests.view` (all-user request visibility and deletion) to `editor` or `viewer`, or granting `requests.own` (the `isRequester` role marker) to non-Requester roles.
- Putting `if is_tv:` / `if is_audiobook:` branches in core engine code (all media-type differences stay behind `MediaTypeDescriptor` / media-type modules).
- Breaking existing bookmarks (`/requests`, `/requests/$kind/$namespace/$value`, `/requests/people/$namespace/$value`, `/add`, `/library?kind=...`) — legacy routes redirect cleanly with `replace`.

---

## Constraints

- **Hard architectural rules (`AGENTS.md`):**
  - Dependency direction: app → parser, never parser → app.
  - No media-type conditionals in core engine code (`src/solarr/library/`, etc.). Media-type-specific row metadata (author, narrator, duration, `cover_aspect`) is provided via `MediaTypeDescriptor` / media-type modules.
  - Any new or changed `/api/v1` route updates OpenAPI, regenerates the frontend TypeScript client and `packages/sdk-python` (`uv run python tools/generate_python_sdk.py`), and keeps `solarr-cli` in step (`docs/development.md`) or documents an explicit CLI exemption.
- **Requester privacy boundary (ADR-0094):**
  - Requester-accessible response models (`RequestableTitleResponse`, `RequestCandidateResponse`, `RemainingRequestsResponse`, `OwnRequestResponse`) must remain library-free (never embed `owner`, `key`, root folder, or profile keys; Admin-only `ListedRequestResponse` continues to include usernames and library targets).
  - The Frontend shell must never call `LibraryRead`-protected endpoints (such as `GET /api/v1/media-kinds` or `GET /api/v1/library/resolve`) for Requesters.
  - Existing security tests calling every native route as a Requester and API key scope tests must keep passing.
- **Optional media kinds (ADR-0093):**
  - When Audiobooks is switched off, no Audiobook tab, `1:1` cover presentation, or Audio quality group is visible anywhere in the UI; editing a shared Custom Format preserves disabled media-kind scopes untouched.
- **External sign-in (ADR-0101):**
  - Switching **Household requests** (`requests.enabled`) off blocks automatic Requester creation on external media-server sign-in and blocks Requester accounts, while linked external Editors and Viewers retain external sign-in unchanged (external Admins are forbidden by ADR-0101).
- **Design system & accessibility (`DESIGN.md`):**
  - WCAG 2.2 AA compliance; responsive validation at `320x568`, `390x844`, `768x1024`, `1024x768`, and `1440x900`.
  - No nested underline tabs or double pill bars; consistent React Aria `Tabs` keyboard navigation.
  - Preserve `--shell-bar-h` CSS custom property publishing on both shells for sticky toolbars and `PhoneFilterBar`.
  - Prerender/hydration discipline in `__root.tsx` remains unchanged.

---

## Approaches Considered

1. **Approach A — Two first-class surfaces, keep `/add` for power adds:**
   Decouple Frontend access from `requests.enabled`, add a symmetric `Manage` ↔ `Discover` switch, adopt media-kind tabs in Library, and keep `/add` in the admin sidebar for custom-profile/folder adds.
   - *Trade-off:* Lower upfront frontend effort than retiring `/add`, but preserves two separate metadata search-and-add experiences for operators.
2. **Approach B — Polish seams in place (Admin-first):**
   Keep `AppShell` (`/library`) as the default home and `requests.enabled` as the single master switch; keep Admin's Requests table inside `AppShell` with a link to `RequestsShell`, and add media-kind tabs to Library.
   - *Trade-off:* Smallest backend footprint, but continues framing the daily-driver Frontend as a secondary family add-on rather than Solarr's real front door.
3. **Approach C — Full Frontend-first (`/discover` home), Admin back-office, retire `/add` (Picked):**
   Make `/discover` the default front door once setup is complete (always available to Admins/Editors/Viewers; `requests.enabled` scoped to household Requester access), fold `/add`'s options modal into `/discover`, retire `/add` from the sidebar once parity is complete, and split Library into `Movies | TV | Audiobooks` underline tabs with medium-native artwork and facts.
   - *Trade-off:* Highest upfront scope across backend permissions, preferences, shell routing, and Discover intake — mitigated cleanly by shipping as **three vertical slices** where Slice 1 is fully independent and Slice 3 builds on Slice 2 (retaining `/add` until Slice 3 lands).
   - *Why picked:* Best matches how Solarr is actually used — configure once in the Backend, live day-to-day in the sleek Frontend, and keep Movies, TV, and Audiobooks visually untangled everywhere they are browsed.

---

## Permission Matrix & Route Dependencies (ADR-0054 & ADR-0094 Amendment)

*My call (refined with Codex):* Introduce a dedicated `discover.browse` permission so read-only discovery is decoupled from request submission, household request administration (`requests.view`), and the Requester role marker (`requests.own`, which remains exclusive to `requester`). API key access retains its existing scope; request submission remains account-only (`users_only=True`).

| Capability | Admin | Editor | Viewer | Requester |
|---|---|---|---|---|
| Permissions | existing + `discover.browse` | `library.read`, `library.manage`, `discover.browse` | `library.read`, `discover.browse` | `requests.own` (only) |
| Browse `/discover`, Title & Person pages | Always | Always | Always | Only when Household requests is on & kind allowed |
| One-click `Add` (request pipeline) | Yes (unlimited) | Yes (unlimited) | No | Within weekly allowance |
| `Options…` (`AddForm` via `POST /api/v1/library`) | Yes | Yes | No | No |
| Configure Default add destinations (`Settings → General`) | Yes (`settings.manage`) | No (consumes defaults or uses `Options…`) | No | No |
| `/requests` page | All household requests + remove any | Own requests only + remove own | Hidden / not offered | Own requests only + remove own (when on) |
| `Open in Library` & `Manage` (`AppShell`) | Yes | Yes | Yes | No |

### Explicit Backend Dependencies & Browse vs Request Eligibility
- **`DiscoverBrowse`** (`Access(any_of=("requests.own", "discover.browse"), users_only=True)`): guards read-only discovery routes (`discover`, `search`, `titles/{kind}/{ns}/{val}`, `titles/.../explore`, `people/{ns}/{val}`, `people/.../image`, poster/backdrop/item artwork, and `remaining`/browseable kinds).
  - **Separate browse eligibility from request eligibility:** `RequestBrowser` resolves **browse-eligible kinds** separately from **request-eligible kinds**:
    - For `discover.browse` principals (Admin, Editor, Viewer): **all enabled media kinds** are browse-eligible (even when `requests.enabled` is `false` or defaults are unset).
    - For `requests.own` principals (Requester): only their allowed, enabled kinds when `requests.enabled` is `true`.
    - `RequestService.remaining` returns entries for all browse-eligible kinds with a clear `can_request: bool` (false for Viewers, true for Admins/Editors/allowed Requesters) and `set_up: bool` (whether default destinations are configured).
- **`RequestsSubmit`** (`Access(any_of=("requests.own", "library.manage", "requests.view"), users_only=True)`): guards `POST /api/v1/requests` (explicitly excludes Viewers and API keys). `RequestService._allowances` / `_requester` grants unlimited allowances across enabled kinds to accounts holding `requests.view` OR `library.manage` (Admins and Editors), while `requests.own` stays governed by per-user allowances and weekly limits.
- **`RequestsSelf`** (`Access(any_of=("requests.own", "library.manage"), users_only=True)`): guards `GET /api/v1/requests/mine` (so Editors can list their own requests without holding `requests.own`).
- **`RequestsOwn`** (`Access("requests.own", users_only=True)`): stays strictly Requester-only for `GET /api/v1/requests/calendar` (leaving `/calendar` as the full operator calendar for Admins/Editors/Viewers).
- **`RequestsRemove`** (`Access(any_of=("requests.own", "library.manage", "requests.view"))`): guards `DELETE /api/v1/requests/{id}` — `requests.view` (Admin / API key) may remove any active request; `requests.own` (Requester) and `library.manage` (Editor) may remove **only their own** active requests (404 for another user's id). Viewers are refused with `403`, and the UI hides all Remove controls for Viewers even if the account holds historical requests from a prior role.
- **`RequestsView`** (`Access("requests.view")`): stays Admin / API key only for `GET /api/v1/requests` (all users' requests).
- **`SettingsManage`**: stays Admin-only for `GET/PUT /api/v1/requests/defaults` and `GET/PUT /api/v1/requests/enabled`.

---

## Architecture & Delivery Slices

The design splits into **three shippable slices**. Slice 1 is fully independent; Slice 3 builds on Slice 2.

---

### Slice 1 — Library Media-Kind Tabs, Audiobook Framing & Quality Grouping

#### 1.1 Single-kind Library tabs (`frontend/src/features/library-page.tsx`)
- Replace the mixed `All` Library overview and its `KindFilter` dropdown with Discover's full-width underline section tab bar (`Movies | TV | Audiobooks` in host-enabled order, each with its media-kind icon).
- When fewer than two media kinds are enabled, omit the tab bar and render the list directly.
- **Effective kind resolution & state hygiene:**
  - Resolve the active kind consistently across URL state, remembered filters, and scroll restoration: URL `?kind=<enabled>` → remembered Library kind in account page views (ADR-0068) → first enabled kind in host order.
  - Even when a URL carries a `?query=` search without `?kind=`, resolve to a valid single kind (remembered kind → first enabled kind) so Library never falls back to a mixed-media soup.
  - Legacy links with no `kind`, `?kind=all`, or a disabled kind resolve cleanly to the fallback kind without errors.
  - Switching tabs preserves `?query=` and reloads the list for the newly selected kind, while clearing kind-incompatible filters (e.g., `numberingSuggested` when leaving `series`).
  - **Bulk selection hygiene (*my call*):** Clear `selected` state whenever the effective media kind changes (tab switch, disabled-kind fallback, or browser Back/Forward across tabs) so bulk edits never mix incompatible quality domains or kind-specific options.
- **Kind-scoped controls & columns:**
  - Remove `KindFilter` from `FilterBar` and exclude `kind` from the collapsed mobile filter badge count (the active tab is always visible above the bar).
  - Show the *Numbering review* (`numberingSuggested`) filter chip only on the `series` tab (or when explicitly set in the URL).
  - Hide the redundant `kind` column/fact from table/list/poster views and the Options popover in single-kind mode.
- **Empty states:**
  - When the host library has zero titles across all enabled kinds, keep `EmptyLibrary` (setup checklist + CTA).
  - When the host holds titles in other kinds but zero in the active tab, show a clear kind-specific empty state (e.g., "No audiobooks in your library yet") with an action to add/browse one.

#### 1.2 Media-native artwork geometry & audiobook row facts
- **Artwork aspect ratio (`cover_aspect`):**
  - Declare `cover_aspect: Literal["poster", "square"]` on `MediaTypeDescriptor` (`"poster"` for movies/TV, `"square"` for audiobooks) — zero `if is_audiobook:` conditionals in core or frontend.
  - Expose `cover_aspect` on `GET /api/v1/media-kinds` (for Library/Admin) **and** on requester-safe projections (`RemainingRequestsResponse`, `RequestCandidateResponse`, `RequestableTitleResponse`, `OwnRequestResponse`, `ListedRequestResponse`) so the Frontend shell renders `1:1` covers accurately (including historical request rows whose kind is no longer allowed) without ever calling `LibraryRead`-protected `/api/v1/media-kinds`.
  - Extend `Poster` (`frontend/src/ui/poster.tsx`) with `aspect?: 'poster' | 'square'` (`aspect-[2/3]` default, `aspect-square` for `'square'`), applied consistently across Library (`PosterCard`, `LibraryItem`, Title header) and Frontend (`DiscoveryCard`, `RequestList`, `QuickInspect`, `RequestTitlePage`).
- **Audiobook row facts via descriptor & Library field catalog:**
  - Extend `LibraryRowResponse` and `GET /api/v1/library/fields` through the media-type descriptor interface (`LibraryFactsModule`):
    - Add optional row fields `author: str | None`, `narrator: str | None`, and `runtime_minutes: int | None` (populated by media types that have them; null otherwise).
    - Expose per-field kind applicability (`media_kinds: list[str] | None`, null = all kinds) and per-kind default presentation fields in the field catalog / media-kind metadata so:
      - Movies & TV preserve their existing defaults (`year`, counts/status, etc.).
      - Audiobooks default to **Author · Narrator · Duration** on poster cards and list rows, and offer those columns in table view and Options.
      - Video-only fields (`aired`, `network`) do not clutter the Audiobooks Options popover, and audiobook-only fields (`author`, `narrator`) do not clutter Movies/TV.
- **Per-kind Library view preferences (`PATCH /api/v1/session/preferences`, ADR-0062 v2 upgrade):**
  - Extend the account preferences document (`src/solarr/accounts/preferences.py`) with `library.views_by_kind: dict[str, LibraryViewOptions]` alongside legacy `library.views` as fallback (part of the `version: 2` schema with explicit `v1 → v2` upgrade path in `solarr.preferences`, described in §2.2).
  - **Per-field fallback & reset semantics:**
    - Saving from `LibraryOptions` patches only `library.views_by_kind[kind]` for the active layout (`table`, `list`, or `poster`).
    - Setting a layout key under `views_by_kind[kind]` to `null` resets that kind's layout back to that kind's built-in defaults; setting `[]` explicitly chooses an empty list.
    - In `version: 1` (Slice 1), setting `library.views_by_kind.<kind>.<layout>` to `null` removes the per-kind override via RFC 7386 (falling back to legacy `library.views` if present, else built-in defaults; UI Reset writes explicit kind defaults when legacy `library.views` is non-null, and Slice 2's `v1 → v2` migration retires legacy `library.views`).
    - When `views_by_kind[kind]` has no saved entry for a layout, fall back to legacy `library.views`, filtering out field ids inapplicable to `kind`:
      - If the legacy list was **non-empty** (e.g., `["network"]`) and filtering leaves **zero** applicable fields for `kind` (e.g., Audiobooks), treat it as **unsaved** so `kind` gets its built-in defaults (`Author · Narrator · Duration`), matching ADR-0062's tolerant-read rule.
      - If the legacy list was **explicitly `[]`**, preserve `[]` (the reader intentionally chose no facts).
  - Regenerate OpenAPI, frontend TS client, and `solarr-sdk-python`, and update CLI if affected.

#### 1.3 Quality settings grouped by domain
- **Quality Profiles (`profiles-page.tsx`):** When only one quality domain is enabled (Audiobooks off), render the flat list as today. When multiple domains are enabled, render distinct grouped panels (**Video profiles**, **Audio profiles**) — using panels rather than a second underline tab bar so we respect `DESIGN.md`'s *"Never stack underline tabs above underline tabs"* rule (Settings already renders `SectionNav` underline tabs at the top).
- **Custom Formats (`formats-page.tsx`):** Preserve ADR-0090's multi-domain scope support without restricting formats to one domain. When multiple domains are enabled, group enabled formats into **Video formats**, **Audio formats**, and (only when at least one format spans both enabled domains) **Shared formats**. Editing a format preserves any disabled media-kind scopes untouched per ADR-0093.
- **Operational views unchanged:** Activity (`Downloads`, `History`, `Blocklist`, `Unused downloads`), `Wanted`, `Import`, `Calendar`, and `Cleanup` remain unified across all enabled kinds.

---

### Slice 2 — Frontend/Backend Surface Split & `/discover` Home

*Delivery note:* Retain `/add` during Slice 2 so Editors and solo Admins without configured defaults experience zero regression before Slice 3 lands.

#### 2.1 Routes, redirects & multi-hop navigation origin
- **Canonical Frontend routes (rendered in the Frontend shell):**
  - `/discover` — Discover feeds and search across enabled kinds (`Movies | TV | Audiobooks`). Supports `?kind=`, `?feed=`, `?query=`, `?hideAvailable=`.
  - `/discover/$kind/$namespace/$value` — Title detail page.
  - `/discover/people/$namespace/$value` — Person page.
  - `/requests` — Requests status list (`AllRequests` for Admins; `MyRequests` for Editors and Requesters). Lift request-list filters into URL search params (`?status=`, `?media=`, `?q=`) — using `media` instead of `kind` so list filters never collide with legacy Discover `/requests?kind=...` redirects and survive navigation to a title page and back.
  - `/calendar` (Requesters only) — Requester's upcoming dates in the Frontend shell.
  - `/preferences` (Requesters) — Preferences in the Frontend shell.
- **Legacy redirects (`replace: true`) & route-gate alignment:**
  - All legacy and canonical routes carry matching `requester-access.ts` metadata so the root route gate never blocks redirects.
  - `/requests?tab=requests` (even if accompanied by stale Discover query params) takes precedence and normalizes to `/requests`.
  - `/requests?tab=discover`, or `/requests` carrying Discover params (`query`, `feed`, `kind`, `hideAvailable`) without `tab=requests`, redirects to `/discover` preserving those params.
  - Bare `/requests` opens the Requests list (intentional change from today's Discover default, documented in changelog/release notes).
  - `/requests/$kind/$namespace/$value` → `/discover/$kind/$namespace/$value`.
  - `/requests/people/$namespace/$value` → `/discover/people/$namespace/$value`.
- **Multi-hop navigation origin preservation:**
  - Clicking a title row in `/requests` (`AllRequests` or `MyRequests`) opens `/discover/$kind/$namespace/$value` (keeping you in the Frontend surface rather than unexpectedly switching Admins into `AppShell`; operators still have **`Open in Library`** on the title page, plus an optional compact Library link on the row).
  - Propagate a root surface origin (`origin: { to: '/discover' | '/requests', search?: ... }`) through title ↔ person history hops alongside immediate back-link state so `/requests → title → person → title → back` walks cleanly back through the chain to `/requests` with its URL filters intact.
  - Direct deep links with no history state fall back to `/discover` (including for Viewers who have no `/requests` tab).

#### 2.2 Root (`/`) landing, readiness & ADR-0062 `version: 2` migration
- **Preferences `version: 2` upgrade path (`solarr.preferences`):**
  - Per ADR-0062, changing the meaning of an existing key (`start_page: null`) bumps the preferences document from `version: 1` to `version: 2` with an explicit `v1 → v2` upgrade function in `solarr.preferences` so no account's saved preferences are ever reset on upgrade:
    - Preserves all existing v1 layout, view, date, and muted-notice settings verbatim.
    - Maps v1 `start_page: "requests"` → `"discover"`.
    - Keeps v1 `start_page: null` as `null` (which in v2 means **Automatic**: `/discover` once `setupComplete`, else `/library`), and adds explicit `"library"` for users who want to pin `/library`.
  - Existing configured installs with untouched `start_page: null` will land on `/discover` after upgrading and can switch back to `Library` in Preferences in one click.
- **Host-owned readiness projection (`setupComplete` on `SessionResponse`):**
  - Strictly separate from first-account `setup_required` (bootstrap).
  - Computed locally from SQLite / in-memory registries using the exact 5-step rule of `useSetupReadiness` (enabled metadata provider, root folder, quality profile per enabled domain, enabled indexer, enabled download client) — zero outbound network calls, failure-isolated so any unexpected read failure safely reports `false` (landing on `/library`).
  - **Freshness:** Invalidate `sessionQuery()` whenever a setup-relevant mutation succeeds (metadata providers, root folders, quality profiles, indexers, download clients, or media-kind toggles), and ensure `/` uses fresh session data when resolving the automatic redirect rather than stale cached `setupComplete`.

#### 2.3 Frontend shell & Admin shell navigation
- **Frontend shell (`frontend/src/shell/requests-shell.tsx`):**
  - **Brand:** `SolarrMark` + `Solarr` linking to `/discover`. Remove the `[Requests]` pill badge.
  - **Top bar nav (wide) / Drawer (narrow):**
    - `Discover` → `/discover` (active on `/discover` and `/discover/*`).
    - `Requests` (with live count badge when non-zero) → `/requests` (shown to Admins, Editors, and Requesters; omitted for Viewers).
    - `Calendar` → `/calendar` (Requesters only — *my call*: keeps `/calendar` as the single Admin/Editor/Viewer operator calendar in `AppShell` without shell-teleporting links or duplicating a second calendar route).
  - **Trailing controls:**
    - For non-Requesters (`library.read`): a clear **`Manage`** button (`StartLink` with `operatorOnly`, defaulting to `/library`).
    - `RequestNotices` toast slot.
    - `AccountMenu`.
- **Manage / Admin shell (`frontend/src/shell/app-shell.tsx` & `navigation.ts`):**
  - Remove `Requests` from `navigationSections` (no sidebar item that teleports out of `AppShell`).
  - Add a dedicated **`Discover`** mode-switch link at the footer of the desktop sidebar (icon + tooltip in the folded rail) and in the mobile drawer, linking directly to `/discover`.
  - **Sidebar brand link (*my call*):** Keep `AppShell`'s `Solarr` logo inside Manage (`operatorOnly` → `/library`) so clicking the logo inside Manage never ejects the user to the Frontend.
  - **Activity notices across shell switches (*my call*):** Keep `useChangeFeed` mounted in `Shell` (`__root.tsx`); accept cleanly that returning to Manage shows recent history in Activity without replaying already-seen operational toasts, while `RequestNotices` remains active in both shells.

#### 2.4 Decoupling non-Requester Frontend access from `requests.enabled`
- **Both route guard and service layer (`src/solarr/api/requests/routes.py` & `src/solarr/requests/service.py`):**
  - Apply the distinction consistently in `_RequestsRoute` / `_require_requests_enabled` **and** inside `RequestService.request`, `remove`, and `_record` (including inside the write transaction):
    - Enforce `requests_off` (`403`) **only** when the acting principal is a Requester (`requests.own`) and `host.request_switch.enabled()` is `false`.
    - Preserve the transactional switch-off recheck and race test (`tests/test_request_switch.py`) for Requesters.
    - Allow Admins, Editors, and Viewers (per the permission matrix above) to use Discover and permitted request endpoints even when `requests.enabled` is `false`.
  - Keep `POST /api/v1/users` / role assignment blocking creation of `requester` accounts while `requests.enabled` is `false`, and keep Requesters seeing `RequestsOffPage` while `false`.
  - **External sign-in (ADR-0101):** Preserve the distinction between automatic Requester account creation (gated by `requests.enabled`) and external sign-in for already-linked external Editors and Viewers (always allowed regardless of `requests.enabled`; external Admins are forbidden by ADR-0101).
- **Settings → General (`frontend/src/features/general-page.tsx`, Admin-only `settings.manage`):**
  - Reframe the `requests.enabled` toggle as **Household requests** (controls Requester accounts, automatic external Requester sign-in, and weekly limits; operators can always use Discover).
  - Always display `RequestDefaultsPanel` (reframed as **Default add destinations** — root folder and quality profile per enabled kind) regardless of whether **Household requests** is on or off, so Admins can configure defaults consumed by one-click `Add` (for Admins and Editors) as well as Requesters.
- **Non-Requester browsing without Request Defaults:**
  - On `/discover`, allow `discover.browse` roles (Admins, Editors, Viewers) to browse and search any enabled media kind served by an enabled metadata source even when `set_up === false` (defaults not yet configured).
  - Requesters (`requests.own`) still require `set_up === true` to browse/request a kind (preserving ADR-0094).

---

### Slice 3 — Fold `/add` into `/discover`

#### 3.1 Operator-only resolution contract (`GET /api/v1/library/resolve` & batch overlay) & `POST /api/v1/requests` overrides
- Because `RequestableTitleResponse` intentionally echoes the URL's source `(namespace, value)` (e.g., `tmdb:1399` for a TVDB-backed series) and returns `holding: null` for held titles with 0 files (ADR-0094), add a dedicated `LibraryRead`-only resolution surface:
  - **Single-title resolution:** `GET /api/v1/library/resolve?kind=<kind>&namespace=<ns>&value=<val>`
    - Reuses existing bridge, identity, active-removal, and media-type module refusal checks (both whole-title and per-part/season `request_refusal`).
    - Returns:
      - `target`: `{ owner, key, status, so_far } | null` — always identifies held titles even when `file_count == 0`, preserving `status.py`'s `so_far` distinction between fully complete and available-so-far.
      - **`status` precedence (for divided titles with mixed states):** `removing` > `downloading` > `searching` > `partly_available` > `available` > `monitored` > `unmonitored`.
      - `native`: `{ namespace, value } | null` — the resolved native source identifier.
      - `addable`: `boolean`, `unavailable_reason`: `unbridged | ambiguous | removing | kind_off | refused | null`, and `refused_parts: list[str]` (individually refused season/part keys on a held divided title).
    - **Provider failures:** Transient metadata provider errors during bridge resolution return `503` (`source_unavailable`), rendered as a retryable error in the UI — **never** misreported as `unbridged` and **never** enabling `Add`.
  - **Feed/search/spotlight batch overlay:** `POST /api/v1/library/resolve/batch` (behind `LibraryRead`, bounded to ≤50 items per request, local library-index + warm bridge-cache check only — zero outbound provider calls!) returning `{ kind, namespace, value, owner, key, status, so_far }` per unambiguous matched candidate so `DiscoveryCard` (across all loaded `CandidateGrid` pages via chunked `useQueries`) and `DiscoverySpotlight` slides show live operator badges (`Removing`, `Downloading`, `Searching`, `Partly available`, `Available`, `Monitored`, `In library`) even for 0-file held titles, refreshed automatically via `useChangeFeed` SSE invalidation without touching Requester-shared `RequestCandidateResponse`.
- **Optional operator overrides on `POST /api/v1/requests` (unified intake pipeline):**
  - Extend `RequestTitleBody` with optional operator-only override fields (`root_folder`, `profile`, `minimum_availability`, `numbering`).
  - Only `library.manage` / `requests.view` principals (Admins and Editors) may pass overrides; any Requester (`requests.own`) sending an override is rejected with `403` (preserving ADR-0094).
  - Open read-only `GET /api/v1/requests/defaults` to `LibraryManage` (Admins and Editors; `PUT /api/v1/requests/defaults` stays Admin-only `SettingsManage`) so Editors also see pre-filled defaults in the compact Add modal.
  - Because every Discover add submits through `POST /api/v1/requests`, customized adds are tracked in `/requests` and follow the exact same progress flow (`RequestNotices`, SSE status updates, card badges) with zero duplicate progress pipelines.
- Called **only** when `usePermission('library.read')` is true (including when `holding === null`), keeping `RequestableTitleResponse`, `RequestCandidateResponse`, and Requester boundaries untouched.
- Update OpenAPI, regenerate frontend TS client and `solarr-sdk-python`, add `solarr library resolve` CLI command (`--media-kind`, `--namespace`, `--value`), and register `POST /api/v1/library/resolve/batch` in `NO_COMMAND` as a UI batch overlay per `docs/development.md`.

#### 3.2 Action states & Seerr-style compact Add modal on `QuickInspect` and `RequestTitlePage`
- **Requester (`requests.own`):** unchanged (`Request <kind>` / season selector, weekly quota hints; zero calls to `/api/v1/library/resolve` or `/api/v1/requests/defaults`).
- **Viewer (`library.read`, no `library.manage`):** shows availability / operator `In library` status and **`Open in Library`** when `target !== null`; no `Add` or `Remove` actions (even for historical request rows).
- **Admin & Editor (`library.manage`) — strict precedence across states (centralized across `TitleAction`, `QuickInspect`, `SeasonRequestBar`, and `TitleStage`):**
  1. **Resolution pending / failed (`503` / network error) or `addable === false` (unbridged, ambiguous, removal underway, kind off, refused):**
     - **Takes precedence over every other state** (including held-title actions and `SeasonRequestBar`).
     - Title detail remains readable; show retryable error (on transient failure) or clear non-destructive unavailable status (never enabling `Add`).
  2. **New title (`target === null`), `addable === true`, defaults NOT configured (`set_up === false`):**
     - Defaults are explicitly required before adding a new title from Discover: show a clear prompt to configure **Default add destinations** (with a direct link to `/settings/general#requests` for Admins with `settings.manage`, or an admin hint for Editors).
  3. **New title (`target === null`), `addable === true`, defaults configured (`set_up === true`):**
     - Primary **`Add <movie|audiobook|N seasons>`** opens a **compact Add modal** (Seerr-style) pre-filled with the host's configured defaults (`root_folder`, `profile`, plus kind-specific `minimum_availability` / `numbering` when applicable). Operators confirm in one click or override folder/profile/options for that title, submitting through `POST /api/v1/requests` so it is tracked in `/requests` and `RequestNotices`.
  4. **Held title (`target !== null`) with 0 files or missing/unmonitored parts (`addable === true`):**
     - Show **`Open in Library`** (`/library/$owner/$key`) plus reconciled live status badge (`Searching`, `Downloading`, `Partly available`, `Monitored`, or `In library`).
     - Keep direct one-click **`Add`** / season-add ONLY for parts that do **not** already have an active request row and are **not** in `refused_parts` (no destination modal needed because the held target already has its folder and profile).
     - **Operator held-title request without defaults (`RequestService._record`):** When the acting principal holds `library.manage` / `requests.view` and the target is already held in the library, skip the missing-defaults check; Requesters keep the existing defaults-required check BEFORE `find_held()` per ADR-0094.
  5. **Fully available title (`target !== null`, complete, `so_far === false`):**
     - Show **`Open in Library`** beside the `Available` state.

#### 3.3 Retiring `/add` cleanly
- Extract `AddForm`, `useSearchAdded`, `CandidateCredits`, `CandidateExternalLink`, `candidateExternalLink`, `Outcome`, `AddSearchForm`, and `AddResults` from `add-page.tsx` into a shared module (`frontend/src/features/add-form.tsx`) used by Import (`import-add.tsx`, preserving `withoutSearch`) and Command Palette (`command-palette.tsx`).
- Remove `Add` from `navigationSections` (`frontend/src/shell/navigation.ts`).
- Convert `/add` (`frontend/src/routes/add.tsx`) into a redirect route (`replace: true`) to `/discover` for `discover.browse` roles (keeping `/add` closed with `404` for Requesters via `closeToRequesters`):
  - `/add?kind=<kind>&query=<q>` → `/discover?kind=<kind>&query=<q>`.
  - Unqualified `/add?query=<q>` → `/discover?query=<q>` (landing on the resolved Discover tab, where switching media tabs preserves `?query=`).
- Update remaining links targeting `/add`:
  - `EmptyLibrary` ("Open Discover") & `LibraryPage` empty-tab CTA → `/discover`.
  - `ShellCommandPalette` fallback search action → `/discover?query=...` (keeping in-palette cross-kind metadata search and `AddForm` quick-add modal intact).
  - Setup checklist / empty-state links across Admin pages → `/discover`.

---

## Documentation Updates

- Update [DESIGN.md](../../../DESIGN.md) to reflect the two-surface model (`/discover` + `/requests` Frontend vs Manage console), single-kind Library underline tabs, `1:1` square covers, domain-grouped Quality settings, and retirement of `/add`.
- Update [PLAN.md](../../../PLAN.md) product identity sentence to reflect unified household media management with optional media shelves and Frontend/Backend surfaces.
- Add ADR amendments to [ADR-0054](../../adr/0054-user-accounts-and-built-in-roles.md), [ADR-0062](../../adr/0062-per-account-interface-preferences.md), [ADR-0068](../../adr/0068-remembered-page-views.md), and [ADR-0094](../../adr/0094-requester-role.md).
- Add changelog fragments under `docs/changelog/` for each shipped slice.

---

## Follow-up (After Core Slices 1–3)

- **`solarr discover` CLI surface (for agents & terminal workflows):**
  Expose discovery feeds, search, title details/explore (similar titles, recommendations, cast/crew, collections), and person lookups through `packages/cli` (`solarr discover ...`), so users running AI agents can ask for recommendations and get live, availability-annotated suggestions straight from their Solarr host.
  - *Note for that follow-up:* Today `/api/v1/requests/discover`, `/search`, `/titles/...`, and `/explore` are `users_only=True`, while `solarr-cli` commonly authenticates with an API key. Keep existing API-key restrictions intact through Slices 1–3; separating read-only `discover.browse` in Slice 2 sets up that follow-up cleanly later without weakening account-only attribution on request writes.

---

## Left to the Builder

- Exact Tailwind spacing, icon glyphs, and responsive breakpoints consistent with `tokens.css` and `DESIGN.md`.
- Exact i18n message keys and English copy for `Manage`, `Discover`, `Household requests`, `Default add destinations`, `Options…`, `Open in Library`, `In library`, and empty-tab messages.
- Internal naming of `RequestsShell` vs `FrontendShell` / `DiscoverShell` and exact module split for extracted `add-form.tsx`.
- Exact TanStack Query invalidation keys after `AddForm` succeeds inside `QuickInspect` or `RequestTitlePage`.
- Detailed test plans (backend pytest unit/API/permission/race/v1→v2-migration tests, frontend Vitest tests, OpenAPI/TS/Python SDK regeneration check, and focused browser verification via `tools/ui_verify.py` across desktop and mobile viewports).
