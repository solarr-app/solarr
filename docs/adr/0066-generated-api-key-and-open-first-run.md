# ADR-0066: Generated API key and a first run behind a setup code

Status: accepted (2026-10-18, decided with the maintainer).
Supersedes: the **API key** requirement and the **Bootstrap** section of
[ADR-0054](0054-user-accounts-and-built-in-roles.md); its accounts, roles,
sessions and throttling stand.

## Problem

A host could not start without `SOLARR_API_KEY`, so every operator had to
invent a key. People chose a password-like `change-me` (the README showed it),
and that key was the only way into a host's first-run setup: the browser
signed in with it to open a *setup session* that could create the first
administrator. The key was both an integration credential and a bootstrap
password, and it was as weak as whatever the operator typed.

## Parity

Consistent with the \*arr applications: a key generated on first start and
kept in a configuration file in the data directory, an environment override
that wins and is never written back, a settings page that shows, copies and
regenerates the key, and a first run that asks the operator opening a fresh
instance to set the administrator's credentials.

## Decision

**Generated key.** On first start the host generates 32 lowercase hex
characters (`secrets.token_hex(16)`, the usual \*arr key shape) and keeps
them in `config.toml` beside the library database: one `api_key = "…"` line
under a comment saying Solarr owns the file. The file is written to a private
temporary file (`O_EXCL`, mode 0600), flushed and fsynced, then linked into
place on first creation (so a concurrent first start reads the winner's key
rather than overwriting it) or renamed over the old file on regeneration; the
directory is fsynced after. Where the filesystem refuses hard links (CIFS,
FUSE, some Docker Desktop mounts) the first write falls back to an exclusive
create (`O_CREAT|O_EXCL|O_NOFOLLOW`, 0600, fsynced), which still never
overwrites. A key file found readable by others is narrowed to 0600 with a
warning. A file that is not valid TOML, or whose `api_key`
is blank, refuses the start with a message naming the file; a file with no
`api_key` line gets a fresh key. The key is never logged or printed.

*Why TOML beside the database:* the data directory is already where the
database, its lock and `logs/` live, so one backup unit and one Docker volume
hold it; Python reads TOML with the standard library (`tomllib`), so there is
no new dependency, and operators can read and comment it. Keeping the key
in the database was rejected because the maintainer asked for a
configuration file, and because a database restored for a trial would then
answer to production clients' key.

**Override.** `SOLARR_API_KEY`, when set and non-empty, wins and is never
written to the file. Settings shows such a key as set by the environment and
offers no regenerate; the host answers a regenerate with 409. Deployments that
set it (a shared-hosting deployment, the Docker test stacks, the dev lab) keep working unchanged.

**Settings.** `GET /api/v1/settings/api-key` answers `{api_key, source}` with
`Cache-Control: no-store`; `POST /api/v1/settings/api-key/regenerate` replaces
the key. Both need `settings.manage` (administrators and the key itself).
Settings → General (a new section for host-wide settings) shows the key masked
until *Show key*, *Copy key* copies it without showing it, and *Regenerate
key* asks first, warning that every connected app loses access until given
the new key. Every API-key check reads the current key on each request, so a
regenerated key is in force at once on the native `X-Api-Key`, the
compatibility surfaces' `X-Api-Key` and `?apikey=`, SignalR handshakes and
indexer sync. Long-lived connections opened with the old key end too: a
SignalR socket re-checks its credential at each keepalive tick or event and
closes with 4401, and a native change feed ends at its next idle tick.
Browser sessions never depended on the key and stay signed in. A request
that presents a wrong `X-Api-Key` is refused with 401 even when it also
carries a valid session cookie: a client that sends a key means that key.

**First run behind a setup code.** While the host has no account, every page
sends the browser to *Create administrator*, and `POST /api/v1/users` admits
a caller with no credential (`Access.first_run`) only with the start's
one-time setup code in the body (`setup_code`).

When `serve` starts (after seeding) on a host with no account, it generates
the code with `secrets`: 12 characters of Crockford base32, shown as three
groups of four (`XXXX-XXXX-XXXX`, 60 bits). The code lives in memory only. It
is logged once at WARNING, to the host's log and the server console, as an
action: "No administrator yet. Open <URL> and create one now with setup code
… (valid until an administrator exists; restarting issues a new code)",
naming the seeding variables for automated deployments. Nothing else logs it,
and the console's credential filter leaves it readable. The comparison
ignores case, spaces and hyphens (and reads I and L as 1, O as 0), and uses
`hmac.compare_digest`. A missing or wrong code gets 403 saying to copy it from
the log; every first-run attempt reserves a failure against the caller's
address in the sign-in throttle, released only for the right code, so the
code cannot be guessed (10 per 10 minutes per address, then 429 even for the
right code).

The create runs with `first_only`, checked inside the write coordinator's
critical section, so of any number of concurrent holders of the code (or one
racing startup seeding) exactly one creates an account; the rest get 403. The
creator is signed in as the new admin, the code is discarded, and from then on
an anonymous create gets 401. A host whose administrator was seeded, or
created offline, has no first run and issues no code. An API-key caller can
still create the first admin without a code (automation and the CLI over
HTTP). A browser request must also carry an `Origin` matching the address it
was sent to; a wrong `X-Api-Key` is refused, never treated as a first visitor.

*Threat model.* Reaching the port is no longer enough to claim the host:
neither a stranger who finds an exposed fresh host nor a page that rebinds its
DNS name to the host's address (which passes the Origin check) knows the code,
which only the operator's log shows. The code in the log is single-use and
useless once the administrator exists, so the log's later readers gain
nothing from it, and a restart rotates it. The code replaced an earlier
allow-list of local host names for the first run, which added friction for
public hostnames (seedboxes) without covering them.

The first account must still be an admin. The API-key form of
`POST /api/v1/session` and the in-memory setup session are removed: the
browser never signs in with the key (the body is refused with 422), and
`principal` is now only `user` or `api_key`.

**Automated deployments.** `SOLARR_ADMIN_USERNAME` with
`SOLARR_ADMIN_PASSWORD` or `SOLARR_ADMIN_PASSWORD_FILE` (one trailing line
break dropped, as Docker secrets have one) creates the first admin when
`serve` starts on a host with no account; with any account present they are
ignored with one info log line. Both a username and exactly one password form
are required, and the username and password are validated before the host
starts, each error naming its own variable; an incomplete or conflicting set
refuses `serve`. `SOLARR_ADMIN_PASSWORD` is removed from the process
environment once read, and the file form is the recommended one. The password is
never logged (`InitialAdmin` keeps it out of `repr`).

**Offline CLI.** `solarr --database PATH user …` now works with the host
stopped (the database lease refuses it while a host runs), with the same rules
as the API. `user create` is a second name for `user add`, and
`--password-file PATH` joins `--password-stdin` and the prompt; a password is
never an argument, and option abbreviations are off so `--password` cannot
become `--password-file`.

**CLI and the key file.** Server commands keep taking the key only from
`SOLARR_API_KEY`. They address a host by URL, which may be another machine,
so reading a local `config.toml` would silently pair one host's key with
another's address; the error when it is missing says where an admin finds
it. The README notes the key is the `api_key` line of the file.

## Alternatives

- *Keep the key as the bootstrap credential* (ADR-0054) — keeps the weak
  operator-chosen key at the centre and makes every new operator invent one.
- *Generate an initial admin and log its password* — puts a lasting
  password in the log, which Solarr's diagnostics expose to every role; the
  setup code is dead by the time anyone can read the log in the web UI.
- *Open first run, whoever arrives first* — lets a stranger or a DNS-rebinding
  page claim an exposed fresh host before its operator does.
- *Restrict first run to local addresses or allowed host names* — breaks or
  burdens the common remote-host (seedbox) install, where nobody reaches the
  host from its own address, and still leaves allowed names claimable.
- *Server commands read `config.toml` beside `--database`* — `--database`
  already means "offline, direct database", and a server command's URL is not
  tied to that file.

## Consequences

- Creating the first admin through the web UI needs access to the host's log
  (`docker compose logs`, the console). The README walks through it: start,
  copy the code, open the UI, create the admin; seeded deployments never see
  a code.
- Backups must include `config.toml` (docs/backup-restore.md); a restored host
  without it generates a new key and connected apps need it.
- The Docker healthchecks read the public `GET /api/v1/session` instead of
  `/api/v1/health` with the key, so they work with a generated key.
- `SessionResponse.principal` loses `setup`; the generated web client and the
  sign-in page drop the API-key step.
