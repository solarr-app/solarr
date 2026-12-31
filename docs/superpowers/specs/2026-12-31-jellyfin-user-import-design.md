# Jellyfin user import and sign-in: design

- Date: 2026-12-31
- Status: approved 2026-12-31
- Issue: [#126](https://github.com/solarr-app/solarr/issues/126)
- Builds on: [ADR-0054](../../adr/0054-user-accounts-and-built-in-roles.md), [ADR-0067](../../adr/0067-out-of-process-plugin-execution.md), [ADR-0094](../../adr/0094-requester-role.md)

## Intent

Household members already have an account on Jellyfin, the media server they watch on. Today an admin must create each Solarr account by hand and share a second password. Connecting Jellyfin lets household members sign in to Solarr with their Jellyfin credentials (password or Quick Connect) right away — or lets an admin pre-import or restrict access to chosen people — without creating or sharing another password.

**Goals**

- **First-sign-in auto-creation (on by default, toggleable in Settings → Users):** when enabled *and* `requests.enabled` is on, any active (non-disabled) Jellyfin user can sign in on day one via password or Quick Connect and is automatically provisioned as a `requester` with the usual default weekly limits. When `requests.enabled` is off, auto-creation does not run (so connecting Jellyfin for cleanup/library updates never silently grants `viewer` / `library.read` access). Turning the toggle off restricts external sign-in strictly to explicitly imported/linked accounts (superseding #126's initial import-only draft while preserving import-only as a one-click setting).
- **Manual import:** admins can still import chosen people ahead of time in **Settings → Users** and via `solarr user`, with already-imported people marked and never added twice. When no auth-capable media server is connected, the page explains how to connect one under Settings → Media servers.
- Identity matches strictly by `(media_server_key, external_user_id)`, never by username. Renaming a person in Jellyfin breaks nothing, and an existing Solarr account of the same name is never taken over.
- Imported accounts default to `requester` (with the usual default limits) when Requests is enabled, or `viewer` when Requests is off, and may hold any non-Admin role (`requester`, `viewer`, `editor`). Auto-created accounts always start as `requester`.
- Admins can also link an existing non-admin local account to an unlinked Jellyfin person (dropping its local password), and detach a linked account back to a local password so it keeps its requests and preferences if promoted to Admin or if the Jellyfin server is removed. An account always has one auth source at a time.
- Sign-in offers an explicit **Sign in with Jellyfin** option beside local sign-in (shown when an enabled auth-capable server either has linked accounts or allows first-sign-in auto-creation), supporting both Jellyfin username + password and **Quick Connect** when enabled on the server.
- Solarr stores neither the Jellyfin password nor the Jellyfin access token, and logs out the ephemeral Jellyfin session right after verifying identity.
- Existing brute-force throttling applies. Admins keep a local password and always sign in locally.
- When Jellyfin is unreachable, the sign-in page says so in words distinct from wrong credentials; people already signed in stay signed in.
- Disabled or removed Jellyfin users are blocked at their next sign-in; existing sessions end on sign-out, 30-day idle expiry, or admin removal/unlinking in Solarr.
- Local accounts created by hand continue to work unchanged.
- The media-server plugin contract stays server-agnostic so another media server can offer the same later.

**Non-goals (possible follow-ups)**

- Filtering "Available" by what the linked person may open in Jellyfin.
- Implementing user sign-in on other media server plugins (Audiobookshelf, Plex, Emby) in this slice.
- Background polling to revoke active Solarr sessions when a Jellyfin account is disabled.
- Allowing one account to authenticate with both a local password and Jellyfin at the same time.

**Anti-goals**

- A Jellyfin-linked account ever holding or signing in as `admin`.
- Auto-creating `viewer` or `editor` accounts on first sign-in (auto-creation only ever grants `requester`, and only while `requests.enabled` is on).
- Sending a local Solarr account's password to Jellyfin.
- Taking over an existing Solarr account because its name matches a Jellyfin user.
- Persisting or logging Jellyfin passwords, Quick Connect secrets, or access tokens.
- Blocking `GET /api/v1/session` on a network call to Jellyfin (admins must always reach sign-in instantly even when Jellyfin is down).

## Approaches

- **A. Explicit sign-in mode (local vs linked media server, with Quick Connect) + opt-out first-sign-in auto-creation (on by default for Requester) + manual import/link behind optional media-server plugin protocols (chosen).** On `/login`, visitors switch between **Jellyfin** (password or Quick Connect) and **Solarr account**. Local passwords never touch Jellyfin, Jellyfin renames onto an existing local username still sign into the right linked account by ID, Quick Connect sits naturally beside Jellyfin password sign-in, and households get zero-setup sign-in out of the box (matching Seerr) while admins can flip one switch to require explicit import. The plugin contract adds optional `@runtime_checkable` protocols on `MediaServer` (matching `LibraryUpdatingMediaServer`), keeping contract version 1.
- **B. Import-only without first-sign-in auto-creation.** Forces the admin to manually import every household member before anyone can log in, even when default weekly request limits already bound what a new Requester can do. Kept as the "toggle off" behavior instead of the only mode.
- **C. Single unified username/password form (local-first routing, no Quick Connect).** Simpler form, but has no home for Quick Connect, leaves household members unsure which password to type, and breaks if a Jellyfin user is renamed to match an existing local username.
- **D. Direct Jellyfin HTTP calls inside `AccountService`.** Rejected: bypasses the plugin boundary and supervised call channel (ADR-0018, ADR-0067) and couples accounts to Jellyfin.

## Design

### 1. Media server plugin contract (`solarr_plugin_api` + Jellyfin)

Additive optional protocols in `packages/plugin-api/src/solarr_plugin_api/media_server.py` (contract version stays `1`; ADR-0067 Decision 5):

- `MediaServerUser(id: str, username: str, disabled: bool = False)` (frozen dataclass, non-blank `id` and `username`).
- `QuickConnectChallenge(secret: str, code: str)` (frozen dataclass, `secret` marked `repr=False`).
- `@runtime_checkable class AuthenticatingMediaServer(Protocol)` — manifest capability `"user-auth"`:
  - `list_users() -> tuple[MediaServerUser, ...]`
  - `authenticate_user(username: str, password: str) -> MediaServerUser | None` — returns the verified user, `None` when credentials are rejected or the user is disabled, or raises on transport/server error.
- `@runtime_checkable class QuickConnectMediaServer(Protocol)` — manifest capability `"quick-connect"`:
  - `quick_connect_enabled() -> bool`
  - `start_quick_connect() -> QuickConnectChallenge`
  - `check_quick_connect(secret: str) -> QuickConnectState` (`Literal["pending", "authenticated", "expired"]`) — returns `"expired"` instead of raising `LookupError` so the state crosses `ProcessPluginChannel` cleanly (`error_frame` only preserves `TimeoutError` and `ReleaseFetchError`).
  - `complete_quick_connect(secret: str) -> MediaServerUser | None` — exchanges the approved secret for `MediaServerUser`, or `None` if refused/disabled.
- `POOLS["media server"]` in `src/solarr/plugins/runtime.py` rises from `1` to `4` so a long-running cleanup `snapshot()` never stalls sign-ins or Quick Connect polls.

**Jellyfin adapter (`src/solarr/builtins/jellyfin.py`, `_jellyfin.py`):**

- Manifest adds `"user-auth"` and `"quick-connect"`.
- `list_users()` uses the configured admin API key on `GET /Users` (already used by `snapshot()`), reading `Id`, `Name`, and `Policy.IsDisabled`.
- User auth and Quick Connect calls do not send the admin API key; they send `Authorization: MediaBrowser Client="Solarr", Device="Solarr", DeviceId="solarr", Version="<version>"` (stable `DeviceId` avoids filling Jellyfin's Devices list).
- `authenticate_user()` refuses blank username/password as `None`, posts `{"Username", "Pw"}` to `POST /Users/AuthenticateByName`, treats HTTP `401` or `Policy.IsDisabled` as `None`, and on `200` immediately performs best-effort `POST /Sessions/Logout` with the returned `AccessToken` before discarding it.
- Quick Connect uses `GET /QuickConnect/Enabled`, `POST /QuickConnect/Initiate`, `GET /QuickConnect/Connect?secret=...` (HTTP `404` → `"expired"`), and `POST /Users/AuthenticateWithQuickConnect` (`{"Secret": secret}`), followed by the same best-effort `POST /Sessions/Logout` and token discard.
- `MediaServerService` adds typed wrappers with a short auth call budget (`10 s`), redacts passwords/secrets from any exception text (`hidden=(...)`), and translates plugin/transport failures into `MediaServerUnreachable`. `src/solarr/plugins/results.py` registers JSON codecs for each new method.

### 2. Storage and account invariants

One restart-safe migration (`0071_external_user_auth.py`, rebuilding `users`):

- `password_hash` becomes nullable (`String | None`).
- Add nullable `auth_server_key: String | None` (plain `PluginInstance.instance_key`, no cascading FK so deleting/replacing a media server preserves accounts and request history) and nullable `external_user_id: String | None`.
- Table `CHECK` constraint enforces **exactly one auth source** and **no external admins**:
  - Local: `password_hash IS NOT NULL AND auth_server_key IS NULL AND external_user_id IS NULL`
  - External: `password_hash IS NULL AND auth_server_key IS NOT NULL AND external_user_id IS NOT NULL AND role != 'admin'`
- Partial unique index `uq_users_external_identity` on `(auth_server_key, external_user_id) WHERE auth_server_key IS NOT NULL`.
- Host setting `accounts.external_auto_sign_in` in `host_settings`, defaulting to `"true"` (on).
- `tools/prod_snapshot.py` scrubs only non-null `password_hash` rows and scrubs non-null `external_user_id` values (`'scrubbed-' || id`) while preserving constraints.

**AccountService rules (`src/solarr/accounts/service.py`):**

- Allowed roles for linked accounts: `requester`, `viewer`, `editor`. Promoting a linked account to `admin` or linking an `admin` account is refused (`422`).
- **Auto-sign-in eligibility:** `auto_create_active` is true iff host setting `accounts.external_auto_sign_in` is enabled **and** `requests.enabled` is true. A media server accepts sign-in attempts iff it is enabled, `"user-auth"` capable, and either has ≥1 linked account or `auto_create_active` is true.
- **Import (`import_external`):** fetches fresh users from `server_key` outside the write lock, then in one `writes.run(...)` validates all chosen IDs (exist, not disabled, not already linked, valid and unused Solarr username) and inserts them atomically with default role `requester` (if Requests is enabled, with default limits unless overridden) or `viewer` (if Requests is off). Never takes over an existing same-named Solarr account.
- **Link (`link_external`):** links an existing non-admin local account to an unlinked, non-disabled external user on `server_key`, clears `password_hash`, and revokes all of that user's sessions.
- **Unlink / detach (`unlink_external`):** sets a validated local `password_hash`, clears `auth_server_key` and `external_user_id`, and revokes all of that user's sessions.
- While linked, `PUT /api/v1/session/password` (change own password) and `PUT /api/v1/users/{id}` with `password` are refused (`422`); detaching is always explicit.
- Local `sign_in` treats `password_hash is None` like an unknown account (dummy scrypt verify → `401`).
- External `sign_in_external(server_key, username, password)`:
  - Only contacts `server_key` if the server has ≥1 linked account or `auto_create_active` is true (and the server is configured as `"user-auth"` capable); otherwise fails as `401` after dummy work.
  - If the server is missing, disabled, starting, or fails to respond → raises `MediaServerUnreachable` (`503`, releasing the address throttle reservation).
  - Calls `authenticate_user`; if `None` → counts against `LoginThrottle` and returns `401`.
  - Under one `writes.run(...)` transaction (preventing concurrent first-sign-in races):
    - Looks up `(server_key, user.id)`.
    - If found: re-checks it is still linked to `server_key` and non-admin, updates `username`/`username_key` if Jellyfin reported a new valid and unused name (keeping the existing name on collision), and opens the Solarr session.
    - If not found and `auto_create_active` is true: validates `user.username` with `normalize_username`; if invalid or `username_key` already belongs to another Solarr account (for example, a local Admin with the same name), refuses with `409` (`username_taken` — never takes over the local account and never creates a duplicate); otherwise creates a new external `requester` account with default allowances and opens its Solarr session.
    - If not found and `auto_create_active` is false: counts against `LoginThrottle` and returns `401`.
- `principal(token)` never contacts Jellyfin; active sessions remain valid if Jellyfin is unreachable or after a Jellyfin disable/removal until sign-out, 30-day idle expiry, or admin action in Solarr.

### 3. Quick Connect session flow

In-memory bounded challenge store (TTL 10 min, max 256 active challenges, per-address initiation limit through `LoginThrottle`):

- `GET /api/v1/session` stays strictly local/fast (no Jellyfin network call). When signed out and setup is complete, it includes `external_sign_in`: enabled `"user-auth"` servers that either have ≥1 linked account or are eligible under `auto_create_active` (`[{server_key, name, plugin_display_name, supports_quick_connect}]`). Empty when no such server exists.
- `POST /api/v1/session/quick-connect` (`{server_key}`): verifies the server is eligible for external sign-in, checks `quick_connect_enabled` (`409 quick_connect_disabled` if off, `503 auth_server_unreachable` if unreachable), calls `start_quick_connect`, stores `(server_key, secret, expires_at)` under a fresh 32-byte random `challenge_id`, and returns `{challenge_id, code, expires_in}`. Jellyfin's `secret` never leaves the host.
- `POST /api/v1/session/quick-connect/poll` (`{challenge_id}`): checks `check_quick_connect`; returns `{"status": "pending"}` while waiting, `410` if expired, `503` if unreachable (keeping the challenge alive). Once approved, atomically consumes the challenge, calls `complete_quick_connect`, and runs the same lookup-or-auto-create-and-open-session transaction as `sign_in_external`, returning `{"status": "authenticated", "session": ...}` (or `401` if not imported while auto-creation is off, or `409` on a local username collision).

### 4. API, CLI & UI

**API (`src/solarr/api/accounts/`):**

- Extend `SessionBody` with optional `server_key`, `SessionUserResponse` with `auth_source` (`"local" | "external"`) and `auth_server_name`, `SessionResponse` with `external_sign_in`, and `UserResponse` with `auth_source`, `auth_server_key`, `auth_server_name`, `auth_server_available`, and `external_user_id`.
- Add `UsersManage` routes:
  - `GET /api/v1/users/external-sign-in` / `PUT /api/v1/users/external-sign-in` (`{auto_create: bool}`)
  - `GET /api/v1/users/import-sources`
  - `GET /api/v1/users/import-candidates?server_key=...` (returns each remote user's `status`: `available` | `imported` | `disabled` | `username_taken` | `invalid_username`, plus `linked_user_id`/`linked_username` when imported)
  - `POST /api/v1/users/import` (`{server_key, external_user_ids, role?, requests?}`)
  - `POST /api/v1/users/{user_id}/link` (`{server_key, external_user_id}`)
  - `POST /api/v1/users/{user_id}/unlink` (`{password}`)
- Add public login routes `POST /api/v1/session/quick-connect` and `POST /api/v1/session/quick-connect/poll` (listed in `NO_COMMAND` for CLI sync, alongside `POST /api/v1/session`).
- Record the contract change in **ADR-0101** (`docs/adr/0101-external-media-server-accounts.md`), amending ADR-0054.

**CLI (`packages/cli` + `src/solarr/cli.py`):**

- `solarr user list` adds an `AUTH` column.
- `solarr user external-sign-in [on|off]` reads or sets first-sign-in auto-creation. `solarr request enable --help` mentions checking `solarr user external-sign-in` when a media server is connected.
- `solarr user import-list [--server KEY]` lists importable people (`ID`, `USERNAME`, `STATUS`), defaulting when one auth-capable server exists.
- `solarr user import <external_id>... [--server KEY] [--role requester|viewer|editor] [--requests ...]` imports by external ID.
- `solarr user link <username> <external_id> [--server KEY]` links an existing non-admin local account.
- `solarr user unlink <username> (--password-file PATH | --password-stdin)` detaches to a local password (also supported offline with `--database`). `solarr user set-password` refuses linked accounts and points to `unlink`.

**Web UI (`frontend/src`):**

- **Login (`login-page.tsx`):** unchanged when `externalSignIn` is empty. When non-empty, renders a segmented switch (`Jellyfin` | `Solarr account`, defaulting to the external server so household members sign in without an extra click; server picker shown only if >1 server). External mode offers username + password and, when `supportsQuickConnect`, a **Sign in with Quick Connect** button that initiates on click, shows the code with copy + polling state, and offers fallback to password. `503` renders a distinct unreachable message; `409` on local-name collision explains that a Solarr account of that name already exists and suggests signing in with the Solarr account.
- **Settings → Users (`users-page.tsx`):**
  - Adds **Import from Jellyfin** beside **Add user**, plus a toggle **Allow new Jellyfin users to sign in** (on by default) explaining that first-time users get a Requester account with default limits when Requests is on (with a link to Settings → General → Requests if Requests is currently off).
  - When no auth-capable server is connected, the import dialog explains how to connect one and links to `/settings/media-servers`. Otherwise it shows a vertical checklist (per `DESIGN.md`) with already-imported, disabled, and username-conflict rows marked and disabled, plus role (`requester`/`viewer`/`editor`) and requester allowances when `requester` is chosen.
  - Table badges show linked server status (including disconnected/removed server). Row actions offer **Link to Jellyfin** on local non-admin accounts and **Switch to local password** (instead of Reset password) on linked accounts; role select omits `Admin` for linked accounts.
- **Settings → General (`general-page.tsx`):** when an enabled auth-capable media server is connected and automatic sign-in is on, checking or enabling **Requests** displays a short inline notice right under the Requests switch (before and after saving) stating that Jellyfin users can sign in automatically as Requesters with the default limits, with a direct link to **Settings → Users** (`/settings/users`) to review imported users or turn automatic sign-in off.
- **Account menu (`account-menu.tsx`):** hides **Change password** for externally authenticated accounts.

## Verification

- Plugin contract & Jellyfin adapter unit tests (users list, `AuthenticateByName`, `Sessions/Logout`, Quick Connect enabled/initiate/connect/complete/expired, unreachable/5xx handling, password/secret redaction).
- Storage migration `0071` upgrade + downgrade tests, DB CHECK/unique constraint tests, and `prod_snapshot.py` scrubbing test.
- Account service & API tests: auto-create on first sign-in (default on with Requests on; does NOT auto-create Viewer when Requests is off; refuses when toggled off; refuses local username collision without taking over local Admin; concurrent first-sign-in race), manual import, duplicate/conflict/disabled handling, Jellyfin rename + local-name-collision isolation, admin prohibition, link/unlink + session revocation, local-vs-external sign-in, throttle enforcement, unreachable `503` vs wrong password `401`, active sessions surviving unreachable Jellyfin, Quick Connect lifecycle + expiry + replay protection + auto-create vs off refusal, route permission matrix (`test_accounts.py`), and `test_cli_sync.py`.
- Mutation checks on the auth/admin-guard invariants (`docs/development.md#prove-a-test-catches-its-bug`).
- Real-process CLI tests (`tests/test_cli_operations.py`) for `external-sign-in`, `import-list`, `import`, `link`, `unlink`, and offline behavior.
- Frontend tests + focused real-browser verification (`solarr-ui-verify`) across desktop and phone viewports for login (local, Jellyfin password, Quick Connect, unreachable & name-collision states), Settings → Users (auto-sign-in toggle, no-server guidance, import checklist, link/unlink dialogs, linked badges), Settings → General (Requests-enable Jellyfin notice shown when an enabled auth-capable server is connected and `auto_create` is on, hidden when `auto_create` is off or no server is connected), and AccountMenu.

## Left to the builder

- Exact i18n keys, copy polish, ADR-0101 prose, changelog fragment (`docs/changelog/`), SDK/OpenAPI regeneration, and test module organization.
