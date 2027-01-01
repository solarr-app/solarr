# ADR-0054: User accounts with built-in roles

- Status: Accepted
- Date: 2026-10-10
- Changes: the native session contract of
  [ADR-0030](0030-frontend-build-and-runtime-boundary.md); compatibility
  surfaces are unchanged
- Partly superseded by [ADR-0066](0066-generated-api-key-and-open-first-run.md)
  (2026-10-18): the host generates its API key, the first administrator is
  created with a one-time setup code from the host's log, and the browser no longer signs in with the
  key. The **Bootstrap** section and the API-key parts of **Session read** below
  are historical.
- Amended by [ADR-0094](0094-requester-role.md) (2026-12-29): a fourth role,
  `requester`, holds only `requests.own`; `requests.view` belongs to Admin and
  the API key; `requests.own` is the one permission Admin and the API key lack.
- Amended by [ADR-0101](0101-external-media-server-accounts.md) (2026-12-31):
  non-admin accounts may authenticate through an external media server (password
  or Quick Connect) with a nullable `password_hash`, explicit login mode,
  import/link/unlink, and opt-out first-sign-in creation as `requester` while
  `requests.enabled` is on.
- Amended (2027-01-01): added `discover.browse` for `viewer`, `editor`, and
  `admin`, separating Discover browsing from `requests.view` and `requests.own`.

## Problem

The web UI signs in with the host's single API key and the session cookie
holds that key verbatim. Everyone in a household shares one credential with
full power, nobody can be given read-only access, one person cannot be locked
out without rotating the key for every integration, and the key sits in a
browser cookie. The maintainer asked for username + password sign-in,
role-based authorization and user management.

## Upstream reference

Sonarr and Radarr v4 (Settings → General → Security) store one username and
password, offer Forms/Basic/External authentication and "required / disabled
for local addresses", and grant every signed-in browser and every API-key
caller full access. They have no roles and no multi-user support. Solarr
follows them for the API key and for a forms sign-in; roles and multiple
accounts are an explicit Solarr requirement beyond parity. Local-address bypass
and Basic/External modes are not adopted in this slice.

## Decision

**Accounts.** A `users` table holds id, unique case-insensitive username,
password hash, role, created/updated timestamps. Passwords are hashed with
stdlib `hashlib.scrypt` (random 16-byte salt, N=2^15, r=8, p=1, stored as a
self-describing `scrypt$N$r$p$salt$hash` string) so no new dependency is
needed and parameters can be raised later. Passwords are 8–1024 characters.

**Roles and permissions.** Authorization checks named permissions, never role
names, so custom roles can be added later without touching call sites. Roles
are fixed in code:

| Permission | Grants | Viewer | Editor | Admin |
| --- | --- | --- | --- | --- |
| `library.read` | Every native read (GET, SSE change feed, artwork) and read-only computations sent as POST (resolve, previews, format tests) | ✓ | ✓ | ✓ |
| `library.manage` | Library, monitoring, tag assignment, bulk edit, searches, grabs, acquisitions, blocklist, manual import, upgrades, item-file deletion, file organization, cleanup review, server filesystem browsing | | ✓ | ✓ |
| `settings.manage` | Root folders, provider instances, quality sizes/profiles, custom formats, naming, tag definitions, running health checks | | | ✓ |
| `users.manage` | List, create, change and remove accounts | | | ✓ |

A refused permission answers 403; no credential answers 401. Any signed-in user
may read their own session and change their own password (current password
required).

Three reads are `library.manage` rather than `library.read`, because each is the
first step of a manage-only workflow and reaches past the library: server
filesystem browsing (`GET /api/v1/filesystem/directories`), the manual-import
folder scan and its preview (`GET /api/v1/manual-import`, `POST
/api/v1/manual-import/preview`), and the interactive release search (`GET
/api/v1/releases`, which queries every indexer live). File-organization preview
records an operation, so it is `library.manage` too. Discovery search (`GET
/api/v1/metadata/search`) stays `library.read`. The diagnostic log (`GET
/api/v1/diagnostics/entries`) is deliberately `library.read` as well: entries are
redacted before they are stored (credentials, API keys and passwords never reach
it), and a household member who sees something fail should be able to read why
without an admin relaying it. Every route declares its
requirement through one dependency; `tests/test_accounts.py` holds the full
route table and fails for any native route that declares none.

**Sessions.** Signing in creates a server-side session: a 32-byte random token
in an `HttpOnly`, `SameSite=Strict` cookie (Secure on HTTPS), stored only as
its SHA-256 digest with user, creation and last-use times. Sessions expire after
30 days without use; last use is recorded at most once a minute, and each
recording renews the cookie's 30-day `Max-Age`, so expiry slides in the
browser as well. Sign-out deletes the row. Changing a password, role or
removing a user revokes that user's other sessions. The existing Origin check
on cookie-authenticated mutations stays. The cookie no longer carries the API
key; a cookie from an earlier version is simply unauthenticated.

**Session read.** `GET /api/v1/session` answers every caller with 200 —
`{authenticated, setup_required, principal, user, permissions}`, where
`principal` is `user`, `api_key`, `setup` or null and `user` is `{id, username,
role}` for an account. A signed-out caller gets `authenticated: false` and
`setup_required`, which tells the sign-in page whether to ask for the API key
(no accounts yet) or a username and password; that one bit is the only thing it
discloses. A cookie naming no live session is cleared in that answer.

**API key.** `X-Api-Key` keeps full (admin-equivalent) access to the native API,
and the compatibility surfaces (`/sonarr`, `/radarr`, SignalR, indexer sync)
keep authenticating by API key only, matching upstream. The CLI uses the API
key, so `solarr user …` commands recover a locked-out host.

**Bootstrap** (superseded by ADR-0066: the setup session is gone and the
first admin is created without the key). While no account exists, `POST /api/v1/session` accepts the API
key and opens a *setup* session whose only rights are reading the session and
creating the first account, which must be an Admin. Creating it converts the
setup session into that admin's session under a freshly issued token. Setup
sessions belong to no account, so they live in process memory for at most an
hour. Any caller — the API key included — must make the first account an
Admin, so a host is never left with accounts but no administrator. Once any account exists the session
endpoint accepts only username + password; an already-public host is never
claimable by someone without the key. The last Admin cannot be removed or
demoted.

**Brute force.** Failed sign-ins are counted in memory, in a 10-minute sliding
window, per client address and per username, with a limit of 10 in each.

- *Address* is the hard limit. Each attempt is reserved against its address
  before the password is checked and counts as a failure unless it succeeds, so
  parallel requests cannot slip past the limit; once 10 are counted, every
  attempt from that address — a correct password included — answers 429 with
  `Retry-After`. A successful sign-in releases only its own reservation, so an
  account holder cannot reset their address's count by signing in between
  guesses.
- *Username* never stops a correct password. It is consulted only after a
  password fails: past 10 failures for that name, the refusal is 429 instead of
  401. Guessing at someone's name therefore cannot lock them out; the address
  limit is what bounds guessing. The key is the account lookup's own
  normalization (NFKC, trimmed, case-folded), so every spelling that would open
  an account shares its bucket; names no account can have (empty, control
  characters, over-long) share one bucket. A successful sign-in clears it.
- Changing one's own password has its own per-account bucket, so failed
  sign-ins by others cannot block it.
- Keys are stored as fixed-size digests, input far past the username limit is
  refused before it is normalized, expired keys are swept once a window and the
  table is capped, so the throttle's memory stays bounded whatever callers send.
  At most four scrypt computations run at once, bounding the memory a burst of
  attempts can claim.

Unknown usernames are verified against a dummy hash so timing and messages do
not reveal which accounts exist.

Counting by address is only as good as the address the host sees. Behind a
reverse proxy on another host, every client otherwise shares the proxy's
address; such deployments must trust that proxy with `solarr serve
--forwarded-allow-ips` (uvicorn's `FORWARDED_ALLOW_IPS`; default `127.0.0.1`)
so `X-Forwarded-For` is honored, and set `SOLARR_PUBLIC_ORIGIN` to the `https://`
origin so session cookies are marked Secure.

**Open streams.** The SSE change feed outlives the request that authorized it,
so it re-checks its session about every 15 seconds and ends once that session
has been signed out, revoked or has expired.

## Alternatives

- *Custom roles or per-user permission sets* — more UI and storage now with no
  demonstrated need; the permission-based checks keep this open.
- *Open first-run account creation* — lets anyone who reaches an unconfigured,
  already-exposed host claim it.
- *Keep API-key sign-in in the browser* — keeps a shared all-powerful
  credential in cookies and defeats per-person revocation.
- *argon2/bcrypt dependency* — stronger memory-hardness tuning, but scrypt from
  the standard library is adequate and avoids a native dependency.

## Consequences

- Existing deployments sign in once with the API key and create the admin.
- UI fixtures and browser checks create an account instead of posting the key.
- The UI hides actions the signed-in role cannot perform; the host remains the
  authority and answers 403.
- PLAN.md moves multi-user permissions from post-v1 candidates into delivered
  scope. Login throttling is per process and resets on restart.

## Amendment (2027-01-01): `discover.browse` permission

Browsing Discover and viewing title/person pages are separated from household
request administration (`requests.view`) and Requester-only access
(`requests.own`) through a new `discover.browse` permission:

- `viewer` holds `library.read` and `discover.browse` (read-only Discover
  browsing; `403` on submit, own-list, and remove routes).
- `editor` holds `library.read`, `library.manage`, and `discover.browse` (may
  browse Discover, submit requests, and view/remove their own requests without
  seeing anyone else's).
- `admin` (and the API key) holds `ADMIN_PERMISSIONS`, which includes
  `discover.browse` and `requests.view`, and still excludes `requests.own`.
- `requester` remains scoped strictly to `requests.own`.

The native `/api/v1/requests` route guards reflect those roles directly:

| Guard | Requirement | Routes |
| --- | --- | --- |
| `DiscoverBrowse` | `requests.own` or `discover.browse` (accounts only) | `discover`, `search`, title, part items, `explore`, person, artwork, `remaining` |
| `RequestsSubmit` | `requests.own`, `library.manage`, or `requests.view` (accounts only) | `POST /api/v1/requests` |
| `RequestsSelf` | `requests.own` or `library.manage` (accounts only) | `GET /api/v1/requests/mine` |
| `RequestsRemove` | `requests.own`, `library.manage`, or `requests.view` | `DELETE /api/v1/requests/{request_id}` (`requests.view` removes any active row; `requests.own` and `library.manage` remove only their own) |
| `RequestsOwn` | `requests.own` (accounts only) | `GET /api/v1/requests/calendar` |
| `RequestsView` | `requests.view` | `GET /api/v1/requests` |
