# ADR-0102: host-wide default request allowances and per-kind inheritance

- Status: accepted; implemented
- Date: 2027-01-01
- Scope: configurable host defaults for Requester allowances, per-kind inheritance vs overrides, and bulk Requester updates
- Amends: [ADR-0094](0094-requester-role.md)
- Related: [ADR-0101](0101-external-media-server-accounts.md)

## Context

Previously, a new Requester's starting allowances were hardcoded in
`REQUEST_DEFAULTS` (`src/solarr/library/media_types.py`) and materialized into
per-user rows in `request_allowances` whenever a Requester was created,
promoted, imported, or auto-created via an external media server. Administrators
had no host-wide setting to adjust default limits, changing defaults required
editing every Requester individually, and newly enabled optional media kinds
(such as audiobooks) stayed denied even when an administrator wanted household
Requesters to gain access by default.

## Decision

- **Host-wide default allowances in `host_settings`.** Each media kind (keyed by
  its `MetadataKind` value: `movie`, `series`, `audiobook`, never registry owner
  `tv`) stores optional host overrides under:
  - `requests.default_allowance.<kind>.allowed` (`"true"` / `"false"`)
  - `requests.default_allowance.<kind>.weekly_limit` (positive integer string, or
    `""` for unlimited)
  When a key is absent, `RequesterAllowanceDefaults` falls back to built-in
  `REQUEST_DEFAULTS`. One shared resolver provides both an enabled-kinds
  projection and an all-known-kinds limit lookup (used when an update omits
  `weekly_limit` / `Unstated.LIMIT`), cached in memory and published after
  commit under `WriteCoordinator` (matching `RequestSwitch`). No database
  migration is required.
- **Per-kind inheritance by absence of row.** `AccountService` no longer
  materializes default rows into `request_allowances` when creating, promoting,
  importing, or auto-creating a Requester without explicit overrides. At read
  and enforcement time, each enabled media kind uses its stored
  `request_allowances` row (`inherited=false`) when present, and otherwise
  inherits the live host default (`inherited=true`).
- **Intentional amendment to ADR-0094 on newly enabled optional kinds.** Because
  absence of a row means "inherit host default", enabling an optional media kind
  gives accounts without an explicit override for that kind the live host
  default. Built-in `audiobook` still defaults to `allowed=false`, so enabling
  audiobooks alone keeps them denied until an administrator explicitly turns on
  audiobook requests in host defaults — after which inheriting accounts receive
  access automatically while accounts with an explicit audiobook override keep
  their override.
- **Upgrade preservation.** Existing `request_allowances` rows on upgraded hosts
  are never silently deleted. They continue to act as per-user overrides
  (`inherited=false`) until an administrator resets them individually or in
  bulk.
- **Exact `uses_default_requests` contract.** Derived across *all* stored
  override rows for an account (including disabled media kinds):
  - `true` when `role == "requester"` and the account has zero stored override
    rows.
  - `false` when the account has one or more stored override rows (whether
    currently a Requester or a former Requester with kept custom overrides).
  - `null` when `role != "requester"` and the account has zero stored override
    rows.
- **Uniform, non-materializing write semantics.** Both `PUT /api/v1/users/{user_id}`
  and `POST /api/v1/users/bulk-requests` accept the same three allowance fields:
  - `requests`: upsert overrides for *only* the listed kinds (leaving unlisted
    inherited kinds inherited and other overrides untouched).
  - `reset_request_kinds`: delete override rows for *only* the listed kinds.
  - `reset_all_requests`: delete *all* stored override rows for the account
    (including disabled kinds); mutually exclusive with `requests` and
    `reset_request_kinds`.
  Allowance-only updates and resets never revoke user sessions and remain
  refused while Household requests is switched off. `PUT /api/v1/requests/default-allowances`
  remains editable while requests are off so administrators can configure
  defaults before enabling requests.
- **Atomic bulk updates.** `POST /api/v1/users/bulk-requests` validates all
  target accounts inside one `WriteCoordinator.run` transaction (refusing the
  whole batch if requests are off, any target does not exist, or any target is
  not a Requester).

## Alternatives considered

- **Snapshot defaults on creation + bulk copy only:** Simpler storage mental
  model, but changing household policy would always require a second manual bulk
  edit and auto-created Jellyfin accounts would drift from new defaults.
- **Silently deleting existing `request_allowances` rows matching built-in
  defaults during migration:** Risks silently reclassifying an intentionally
  pinned user as inheriting; preserving existing rows and offering one-click
  bulk reset is explicit and reversible.

## Consequences

- Changing host default limits immediately updates all Requesters inheriting
  those kinds, including auto-created media-server accounts.
- `UserResponse.requests` being `null` no longer distinguishes "never a
  Requester" from "former Requester who used host defaults".
- Editors keep `library.manage` access to `GET /api/v1/requests/defaults` (for
  Discover quick-add) without exposing any user counts or identities.
