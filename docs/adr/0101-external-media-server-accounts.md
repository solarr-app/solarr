# ADR-0101: external media server accounts and sign-in

- Status: Accepted
- Date: 2026-12-31
- Issue: [#126](https://github.com/solarr-app/solarr/issues/126)
- Design: [Jellyfin user import and sign-in](../superpowers/specs/2026-12-31-jellyfin-user-import-design.md)
- Amends: [ADR-0054](0054-user-accounts-and-built-in-roles.md) (external auth source, non-admin constraint, opt-out first-sign-in creation), [ADR-0067](0067-out-of-process-plugin-execution.md) (media server worker pool size `1` → `4`)
- Relates to: [ADR-0094](0094-requester-role.md)

## Problem

Household members already have an account on Jellyfin, the media server they watch on. Creating a separate Solarr account and sharing a second password adds friction for every person in the household, while connecting Jellyfin solely for cleanup and library updates already stores its URL and API key. Solarr needs to let household members sign in with their media-server credentials (including Quick Connect) without taking over local accounts, storing media-server passwords or access tokens, or letting a media server compromise Solarr administration.

## Decision

### 1. Optional media-server plugin protocols (contract version stays 1)

`solarr_plugin_api.media_server` adds two optional `@runtime_checkable` protocols alongside `LibraryUpdatingMediaServer`, keeping contract version `1` (ADR-0067 Decision 5):

- `MediaServerUser(id: str, username: str, disabled: bool = False)` and `QuickConnectChallenge(secret: str, code: str)` (`secret` marked `repr=False`), plus `QuickConnectState = Literal["pending", "authenticated", "expired"]`.
- `AuthenticatingMediaServer` (manifest capability `"user-auth"`): `list_users()` and `authenticate_user(username, password)`.
- `QuickConnectMediaServer` (manifest capability `"quick-connect"`): `quick_connect_enabled()`, `start_quick_connect()`, `check_quick_connect(secret) -> QuickConnectState`, and `complete_quick_connect(secret)`.

`check_quick_connect` returns `"expired"` as a value instead of raising `LookupError` because `ProcessPluginChannel` (`error_frame`) only preserves `TimeoutError` and `ReleaseFetchError` across worker boundaries. `POOLS["media server"]` rises from `1` to `4` so a long-running cleanup `snapshot()` never stalls sign-ins or Quick Connect polls.

`MediaServerService` enforces a short `auth` call budget (`10 s`), passes passwords and secrets in `hidden=(...)` when formatting/logging failures, and translates plugin or transport failures into `MediaServerUnreachable`.

The built-in Jellyfin adapter advertises `"user-auth"` and `"quick-connect"`. It uses the admin API key only for `GET /Users`; credential and Quick Connect calls send a client `Authorization: MediaBrowser` header with a stable `DeviceId="solarr"`. After a successful `POST /Users/AuthenticateByName` or `POST /Users/AuthenticateWithQuickConnect`, it immediately performs a best-effort `POST /Sessions/Logout` and discards the access token. Neither passwords, Quick Connect secrets, nor access tokens are stored or logged.

### 2. Single-source account schema invariant

Migration `0071_external_user_auth` rebuilds `users` (preserving `id`s and child foreign keys) so `password_hash` is nullable and adds nullable `auth_server_key` (plain plugin instance key, no cascading FK) and `external_user_id`:

- A `CHECK` constraint (`ck_users_auth_source`) guarantees every account has **exactly one** auth source and forbids external admins:
  - Local: `password_hash IS NOT NULL AND auth_server_key IS NULL AND external_user_id IS NULL`.
  - External: `password_hash IS NULL AND auth_server_key IS NOT NULL AND external_user_id IS NOT NULL AND role != 'admin'`.
- A partial unique index (`uq_users_external_identity`) enforces uniqueness on `(auth_server_key, external_user_id) WHERE auth_server_key IS NOT NULL`.
- `tools/prod_snapshot.py` scrubs only non-null `password_hash` values and replaces non-null `external_user_id` values with `'scrubbed-' || id` so the snapshot satisfies both constraints.

Identity matches strictly by `(auth_server_key, external_user_id)`, never by username. Renaming an external user updates the stored display name only when valid and unused, and never collides with or takes over another account.

### 3. Explicit sign-in mode, Quick Connect, and opt-out first-sign-in creation

- **Explicit mode without blocking `/api/v1/session`:** `GET /api/v1/session` makes no network calls to media servers. When signed out after setup, it returns `external_sign_in`: enabled `"user-auth"` servers that either have at least one linked account or accept first-sign-in auto-creation. Local sign-in never forwards credentials to a media server.
- **Quick Connect:** An in-memory bounded store (`ttl = 600 s`, `max_entries = 256`) maps opaque 32-byte random `challenge_id` values to `(server_key, secret, expires_at)`. Jellyfin's `secret` never leaves the host. Polling consumes the challenge atomically once approved to prevent replay.
- **First-sign-in auto-creation:** Host setting `accounts.external_auto_sign_in` defaults to on (`"true"`). Auto-creation runs only when both that setting and `requests.enabled` are on, and only ever grants `requester` with default weekly limits (never `viewer` or `editor`, so connecting Jellyfin for cleanup never silently grants `library.read`). A username collision with any existing account (such as a local Admin) is refused with `409 username_taken`. When toggled off, only explicitly imported or linked accounts may sign in.
- **Import, link, unlink:** Admins may import chosen users (`requester`, `viewer`, or `editor`), link an existing non-admin local account to an unlinked external identity (clearing `password_hash` and revoking sessions), or unlink an external account back to a local password (revoking sessions). Promoting a linked account to `admin`, changing its password while linked, or setting a password via `PUT /api/v1/users/{id}` is refused with `422`.
- **Availability and sessions:** Server/network failures return `503 auth_server_unreachable` (releasing the password-throttle reservation), distinct from `401` wrong credentials. Active Solarr sessions never contact the media server; they remain valid until sign-out, 30-day idle expiry, or admin action in Solarr. Disabled or removed external users are blocked at their next sign-in.

## Alternatives considered

- **Single unified login form (local-first routing):** Avoids a mode toggle, but has no place for Quick Connect, leaves users unsure which password to enter, and breaks if an external user is renamed to match an existing local username.
- **Import-only with no first-sign-in creation:** Requires manual admin action for every household member before anyone can sign in. Preserved as the behavior when `accounts.external_auto_sign_in` is switched off.
- **Direct Jellyfin HTTP calls inside `AccountService`:** Bypasses the plugin boundary and supervised call channel (ADR-0018, ADR-0067) and couples accounts to one server.
- **Allowing both a local password and external link simultaneously:** Weakens the guarantee that disabling or switching an account's auth source revokes the old credential cleanly.

## Consequences

- Households with Requests enabled and Jellyfin connected get frictionless sign-in (password or Quick Connect) out of the box, while admins can switch auto-creation off with one toggle or CLI command (`solarr user external-sign-in off`).
- Enabling Requests in **Settings → General** surfaces an inline reminder with a link to **Settings → Users** whenever an enabled auth-capable server is connected and auto-creation is on.
- Other media-server plugins can adopt `AuthenticatingMediaServer` and optionally `QuickConnectMediaServer` later without changing account storage, API routes, or UI flow.
- Active Solarr sessions survive Jellyfin outages; revoking an already signed-in person immediately requires removing or unlinking them in Solarr.
