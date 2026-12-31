# Cancel and remove requests: design

Status: proposed 2026-12-31 (amended after Codex review).
Amends: [requester role design](2026-12-29-requester-role-design.md), [ADR-0094](../../adr/0094-requester-role.md).

## Intent

Requesters can currently ask for titles and seasons, and admins can view everyone's requests,
but neither can remove a request once it is recorded. Both need a way to clear requests from
their lists — whether dropping an unwanted pending request or cleaning up completed or
removed entries.

**Goals**

- A Requester can remove any of their own requests (from My Requests, including historical
  `removed` rows, and from the title's page / season list for active requests).
- An Admin can remove any request (from All Requests and via the CLI `solarr request remove`).
- Removing a request clears it from all request lists, calendar entries, and title/Discover
  request badges, and allows the user to re-request that title or season later (subject to
  normal rules: not already available, within weekly limit, media kind still allowed).
- Removing a request does not refund the user's weekly limit.

**Non-goals**

- Unmonitoring library titles/items, cancelling active downloads or searches, or deleting
  library titles/files. Admins continue to manage library state on the title's own library page.
- Bulk-deleting requests or an undo/restore view for removed requests.

**Anti-goals**

- A Requester mutating library state, monitoring, or downloads.
- A Requester discovering whether another user's request ID exists (probing another user's ID
  must return the same 404 as a nonexistent ID).
- Broadcasting private request details or removal activity to unrelated requesters.

## Approaches

- **Approach A — Record-only removal with soft delete (chosen).** Mark the request row with
  `cancelled_at`, hide removed rows from all read surfaces, and leave library state,
  monitoring, searches, and downloads untouched. Fits ADR-0094's requester boundary, works
  uniformly for every request status, avoids breaking shared or admin-added titles, and keeps
  weekly limits non-refundable.
- **Approach B — Record removal + unmonitor and cancel queued search if unshared.** Rejected:
  Solarr does not track whether a title was added by an admin or by a request, so a requester
  cancelling could silently unmonitor an admin-added title.

## Design

### Storage & migration

- Add nullable `cancelled_at: DateTime | None` to `requests` (`RequestRow`, migration `0070`).
- Enable `sqlite_autoincrement=True` on `RequestRow.id` in migration `0070` (via table rebuild)
  so deleting a user whose `ON DELETE CASCADE` removes the latest request rows can never cause
  SQLite to reuse a request ID for a different user's new request.
- Narrow the partial unique index `ix_requests_title` to
  `WHERE target_key IS NOT NULL AND cancelled_at IS NULL` so a user can re-request a title or
  season after removing it.
- Keep migration `0070` restart-safe (like `0069_requests.py`). On `downgrade()`, clear
  `owner = NULL, target_key = NULL` on rows where `cancelled_at IS NOT NULL` before restoring
  the original `ix_requests_title` and dropping `cancelled_at`, so downgrade succeeds after
  re-requests while preserving weekly-limit history.
- Active-request queries (`of_user`, `everyone`, `anything_to_show`) filter
  `cancelled_at IS NULL` (preserving `anything_to_show`'s requester-role branch).
- `counted_since` keeps counting all rows regardless of `cancelled_at`, so removing a request
  does not refund the weekly limit.
- Library title removal continues clearing `owner`/`target_key` on all matching rows (including
  soft-deleted ones).
- `RequestStore.cancel(request_id, *, user_id=None, cancelled_at)` executes a single
  ownership-scoped `UPDATE requests SET cancelled_at = :now WHERE id = :id AND cancelled_at IS NULL`
  (plus `AND user_id = :uid` when `user_id` is given) and returns whether a row was updated.

### API, SDK & CLI

- Add a dedicated auth dependency `RequestsManage` in `src/solarr/api/kernel.py`:
  `Access(any_of=("requests.own", "requests.view"))` (without `users_only=True`, so Admin API
  keys and the CLI work, while retaining the kernel's Origin checks for cookie sessions).
- `DELETE /api/v1/requests/{request_id}` (`operation_id="removeRequest"`, returns `200 OK`
  with `RequestRemovedResponse` `{id, removed}`):
  - Guarded by `requests.enabled` (`_RequestsRoute`, 403 `requests_off` when off).
  - Inside `host.writes.run(...)`, revalidates `requests.enabled` and session/account
    permissions (for cookie sessions, re-reading the principal's current role/permissions).
  - `requests.view` (Admin / API key) may remove any active request (`user_id=None`).
  - `requests.own` (Requester, signed-in account only) may remove only their own active
    request (`user_id=account.id`).
  - Returns `404` if the request does not exist, is already removed, or belongs to another
    user (identical 404 for all three).
  - Logs the removal at info level (actor, request id, title/part).
- Update `docs/adr/0094-requester-role.md` and the route permission matrix tests.
- Regenerate `src/solarr/openapi.json`, `packages/sdk-python/`, and `frontend/src/api/generated/`.
- CLI (`packages/cli`):
  - Add an `ID` column to `solarr request list` so request IDs are discoverable.
  - Add `solarr request remove <id>` calling `DELETE /api/v1/requests/{id}`.

### UI

- **Terminology & confirmation (`DESIGN.md`)**: label the action **Remove request** (not
  "Cancel", which implies stopping downloads). Because removal is irreversible, every remove
  trigger uses `ConfirmAction` with `tone="critical"`, naming the title, season (when divided),
  and requester (on All Requests), and stating briefly that downloads/monitoring continue and
  the weekly limit is not refunded.
- **My Requests & All Requests (`RequestList`)**: add a per-row remove button as an independent
  sibling sitting above the stretched row link (`relative z-[2]`), never nested inside `<a>`.
  Accessible label names the title (and part / requester / date where helpful). Supports
  removing historical `removed` rows as well as active ones, with inline error feedback and
  clean focus restoration after a row disappears.
- **Title page (`TitleAction` & `SeasonGuide`)**: show a remove action next to an active
  request's status (both for whole titles and per requested season, keeping season expansion and
  checkbox selection independent). Clear any stale submission announcement on removal, preserve
  library availability badges, and handle the edge case where removing the last request of a
  disallowed media kind makes the title endpoint return 404 (navigate back to `/requests` or
  show a clean state).
- **Request feedback & mobile sheet (`QuickInspect` & `RequestNotices`)**:
  - Replace the 2-second background search-polling toast with simple, auto-dismissing
    confirmation toasts: on request success (**"Requested `<title>`"** / **"Requested `<n>`
    seasons of `<title>`"**), on `already_available` (**"Already available"**), and on request
    removal (**"Removed request for `<title>`"**). Failures/refusals remain visible (inline in
    the open sheet/page, or as a critical toast). Drop the `searching` phase, persistent
    progress bar, and 2-second polling loop — live status is already shown on My Requests and
    title/Discover badges.
  - In `QuickInspect` on mobile (`mode === 'sheet'`), close the `BottomSheet` automatically
    when a request succeeds (or is `already_available`) so the user immediately sees the feed
    with the updated badge and the confirmation toast. Keep the sheet open on refusal/error so
    the user can read why it failed. Keep the desktop side drawer open (non-modal).
- **Live updates & cache invalidation**: on mutation success, invalidate `['requests']` (which
  covers `myRequests`, `allRequests`, `requestableTitle`, `discover`, `search`, `calendar`,
  and `remaining`). Do not emit new cross-requester changefeed events with private request
  details; cross-session convergence relies on normal refetch/focus/polling.

## Left to the builder

- Exact icon/layout polish, i18n keys, and changelog fragment (`docs/changelog/`).
- Test coverage: backend store/service/API/migration/downgrade/permission-matrix tests, CLI
  tests (204, 404, `requests_off`, `ID` column), frontend component tests (keyboard, focus
  restoration, narrow layout, mobile `QuickInspect` sheet close + confirmation toast, no
  2-second search polling, 404 after removing last disallowed-kind request), and focused UI
  verification.
