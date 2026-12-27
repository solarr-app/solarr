# ADR-0049: Host diagnostics and health checks

Status: accepted (2026-09-25), amended 2026-09-27 and 2026-10-10.

## Problem

An operator diagnosing a broken household install has one signal today:
`GET /api/v1/health` answers `{"status": "ok"}` whenever the process can answer
at all. Nothing says that an indexer stopped answering, a download client
rejects its credentials, a root folder disappeared with an unmounted disk, or
when anything was last looked at. Solarr also keeps no diagnostic log a
browser can read: the five `logging` calls in the host reach only the process's
stderr.

The current-capability check found:

| Surface | What exists | Gap |
| --- | --- | --- |
| `GET /api/v1/health` | Process liveness behind auth, read by the overview's host panel. | No component results. |
| `POST /api/v1/{kind}/test` | Per-candidate probe (`PluginInstanceService.test`), secret values redacted from the message. | Tests a candidate configuration on demand; nothing records the saved instances' state or its age. |
| Instance status | `available` / `disabled` / `unavailable` with the activation failure. | Activation only; says nothing about reachability. |
| Plugin registry diagnostics | Entry points that failed to load or validate. | Not surfaced anywhere. |
| `JobService` (`jobs.py`) | Durable, pollable one-worker jobs; restart marks running work interrupted. | Suitable for expensive checks as is. |
| `logging` | `solarr.*` loggers with no handler; job failures are not logged. | No bounded, redacted, readable store. |
| Compat `/system/status`, `/health` | `status` mirrors upstream build facts; `health` is an empty collection. | Unchanged by this decision (below). |

## Decision

### Checks and their cost

The host owns one diagnostics service (`solarr.diagnostics`). A **health run**
evaluates three categories, each result naming its component:

- **host**: the database answers `SELECT 1`; the app-data volume (the database's
  directory) has free space (error under 100 MiB, warning under 1 GiB); plugin
  discovery produced no load or validation diagnostics (warning otherwise).
- **storage**: every root folder exists, is a directory, is readable, writable
  and traversable by the host process, and has free space (warning under 1 GiB).
- **provider**: every configured indexer, download client, metadata provider
  and notifier. An enabled, running instance is probed with its plugin's own
  `probe()` — the same bounded connectivity contract the settings **Test**
  action uses, so a health result and a manual test cannot disagree about what
  "reachable" means. A disabled instance is reported `disabled` and never
  contacted. An instance whose adapter failed activation is an error without a
  probe.

Every check runs on its own daemon thread under a hard deadline: 5 seconds
for host and storage checks (a `stat` on a dead network mount can block
forever), 15 seconds for a provider probe, or an indexer's own longer timeout
(ADR-0067). Checks run in batches of at most
four concurrent threads, so a run is bounded by `ceil(checks / 4) × deadline`
and a household's handful of providers finish well inside a minute, unless one with a longer timeout does
not answer. A check
that misses its deadline is recorded as an error with the `timeout` guidance;
its thread is abandoned, not interrupted — Python cannot kill a thread, and the
built-in plugins' own per-request socket timeouts end it shortly after.

A run is a `JobService` job of kind `diagnostics.health` on the generic lane,
so it is pollable and durable and never blocks a request. At most one run is
queued or running; asking for another returns the active one. The job's
result document holds the full, already-redacted check results. At startup the
service restores the latest completed run from the job store, so a restart
keeps the last known state and its timestamps instead of forgetting it.

`solarr serve` runs checks at startup and every six hours, matching Sonarr's
`CheckHealthCommand` interval (`TaskManager`, `Interval = 6 * 60`). The
schedule is a `create_app` option that tests and embedders leave off, so no test
host probes its fixtures behind the test's back. The operator can run checks
at any time from the System page.

### Stale and unknown are not healthy

Each result carries `checked_at`. A result older than twelve hours — two missed
scheduled runs — is marked `stale`, and the UI presents it as stale with its
last observed status beside it, never as healthy. A component configured after
the latest run (or before any run) has status `unknown` with no timestamp. A
result for a component that no longer exists is dropped at read time, because
the component list is read live from the configuration stores on every request.
The overall state is healthy only when every check is `ok` (or `disabled`) and
none is stale or unknown.

### Recovery guidance

Each problem carries a stable guidance code (`provider-unreachable`,
`provider-timeout`, `provider-unavailable`, `storage-missing`,
`storage-permissions`, `storage-space`, `host-database`, `host-space`,
`host-plugins`, `indexers-shared-source`, `check-failed`). The host sends codes rather than sentences:
the client owns localized copy (ADR-0032) and links each code to the settings
page that fixes it, or to the documentation when the fix is outside Solarr.

### Diagnostic entries

A bounded in-memory ring buffer handler attached to the `solarr` logger records
INFO and above: time, level, component (the logger name below `solarr.`) and
message, with an exception reduced to its type and message (no traceback, which
can carry paths and values the redactor was never shown). It keeps the newest
1,000 entries and discards the oldest; a message is truncated to 2,000
characters. Entries are process-lifetime only: a restart starts an empty log.
This departs from Sonarr's database log (trimmed after seven days,
`LogRepository.Trim`) deliberately — Solarr's durable evidence already lives in
queue, history and job records, and a second durable store would need its own
retention, backup and migration story for text that is, by definition,
diagnostic. A failed job logs its kind and message.

Amended 2026-10-10. A plugin boundary keeps the plugin's
reason instead of a bare "failed": the instance's configured name plus the
exception's type and message, with that instance's secret values, the
credential patterns below and any URL removed, because the text also leaves
the host as refusals, stored queue messages and probe answers. Identifying
values go in the message text, since the handler keeps no `extra` fields. An
exception's appended message has URLs replaced like a quoted client message.
A job failure is a warning when the operation refused (`ValueError`,
`LookupError`, `OSError`, `TimeoutError`, `RuntimeError`) and an error
otherwise, or for `KeyError`, `IndexError`, `UnicodeError`, `RecursionError`
and `NotImplementedError`, which only a programming error raises; its stored
message then names the type. An unhandled native or compatibility request
exception is an error entry naming method and path (never the query) and
still answers Starlette's own plain 500. A download client whose every
import status poll in a monitor pass failed logs one warning, and one line
when it answers again: an outage repeated each minute would flush
the buffer. Sonarr instead warns on each failed refresh and backs the client
off (1 min, 5 min, 15 min … 24 h; `DownloadMonitoringService`,
`EscalationBackOff`); Solarr has no download client backoff, so it logs the
transition rather than every minute. Indexers do back off
(ADR-0059), with one line when an indexer starts failing and one when it
answers again. Indexer failures are warnings naming
the indexer and its reason, as Sonarr's `HttpIndexerBase` warns
`<indexer> HTTP request failed: [401:Unauthorized] …`. Startup logs one line with version, data directory and each
plugin kind's running, disabled and unavailable instances.

### Durable log files and the debug level

Amended 2026-10-10, from maintainer feedback that a log emptied by a
restart and holding no search detail falls short of Sonarr's. The ring buffer
above is unchanged; a file now sits beside it.

- **Files.** `solarr serve` writes `solarr.txt` (INFO and above) under
  `logs/` in the data directory (the database's directory). This follows
  Sonarr's rotating `logs/sonarr.txt` (`NzbDroneLogger.cs`, 1 MB rolling
  archives) rather than its database log: a file needs no migration,
  survives a restart and a crash, and is what an operator attaches to a bug
  report. Each file rotates at 1 MiB and keeps five older ones
  (`solarr.txt.1` … `.5`), about 6 MiB per log. Sonarr keeps 50 by default
  (`LogRotate`); five bounds a household install's disk and is plenty for
  the days a report needs. A line is `time|level|component|message`,
  Sonarr's own shape, with UTC ISO-8601 times to the second rather than
  Sonarr's local time to the tenth, and the same text an entry gets:
  redacted at capture, an exception reduced to its type and message with
  URLs replaced, no traceback (Sonarr appends the exception's `ToString`). `create_app` takes
  the directory as an option; tests and embedders that leave it unset write
  no file. A directory that cannot be created or opened logs one warning to
  the ring buffer and the host runs without a file, never fails to start; a
  later write failure (a full disk) is one warning, not one per record. Control
  characters in a line become spaces, since release titles are outsiders'
  text.
  Files are not part of the database backup.
- **Debug level.** A persisted host setting, `info` (default) or `debug`,
  following Sonarr's Settings → General → Log Level (`LoggingSettings.js`;
  Sonarr's code defaults to debug, while its own help text says Info, so
  Solarr defaults to the quieter one). It applies at once and after a
  restart. At `debug` a second file, `solarr.debug.txt`, records DEBUG and
  above, as Sonarr's `sonarr.debug.txt` does (`ReconfigureLogging.cs`), so a
  flood of detail never rotates `solarr.txt`'s history away; the ring buffer
  stays INFO and above, as Sonarr's database log does
  (`DatabaseTarget.cs`). There is no `trace` level: Solarr has no HTTP
  tracing to put there.
- **Release rejections.** At debug, an automatic search logs each release it
  did not accept and why (`release '<title>' from '<indexer>' rejected for the
  following reasons: <reason>`), Sonarr's `DownloadDecisionMaker` debug line.
- **Reading files.** `GET /api/v1/diagnostics/logging` answers the level and
  the files present (name, size, modified time); `PUT` sets the level;
  `GET /api/v1/diagnostics/log-files/{name}` downloads one file whole
  (`nosniff`, as an attachment), answering 404 for any name that is not a
  current regular file in that directory; a symlink there is refused. The Events page
  offers both. Compat `/api/v3/log/file` is unchanged; serving it is a
  separate compatibility claim.

### Activity and health transitions

Amended 2026-09-27. The log also says what the host does, at INFO,
so the System page can answer "what is it doing" as Sonarr's Events page
does:

- **Domain events.** One subscriber on the host event bus
  (`solarr.activity`, component `activity`) writes a line per grab (release,
  target and items, indexer, client), import (marked when it is an upgrade),
  library addition, library removal and monitoring change. A target is named
  by its library title plus the item labels when the record covers only some
  of its items. `TargetRemoved` carries the title the target had, because
  nothing can look it up after the removal. The native `POST /api/v1/movies`
  and `/api/v1/series` creates now publish `TargetAdded` like the metadata
  add. One edit announces every episode it touches, so a target's monitoring
  events within two seconds of its logged line are that one line (a fixed
  window per target, so edits of two targets interleaving still collapse).
  A target the library cannot name is written as `owner/key`.
- **Automatic search.** Each automatic search logs its outcome with counts:
  the query, releases returned, indexers that answered of those eligible,
  releases accepted, and whether it grabbed, reused an active transfer or
  why nothing was grabbed (`acquisition`). A grab names its release once, in
  its activity line; the search line keeps only the counts. The host has no RSS sync yet; when one lands, its pass
  logs the same shape.
- **Download monitor.** A pass that imported or failed a transfer logs its
  counts (checked, imported, failed, still downloading), and each failed
  transfer is a warning naming its query and message
  (`acquisition_monitor`). A line quoting a client's or job's own message
  (search reason, download failure, job failure) replaces URLs with `(url)`
  (`solarr.log_text.strip_urls`): such a message can echo a release link
  whose signed token or tracker pass is no configured secret. A pass that only found transfers still
  downloading writes nothing: it repeats every minute and would push
  everything else out of the 1,000-entry buffer within a day.
- **Jobs.** A job logs when it starts and finishes (with its duration) and
  when it fails, each as the job store recorded it, so a job cancelled while
  it ran logs its cancellation; construction logs each job a restart
  interrupted (`jobs`).
  Search-lane jobs log only their failure: the search line is their outcome,
  and an upgrade sweep runs one per item.
- **Health runs** log transitions, not state. Against the previous run's
  results (restored from the job store at startup, so a fault that outlives a
  restart is not a transition), a fault that starts is logged at its level
  as "started failing" (also when an instance joins a fault others already
  had), one whose status, message or guidance changed as "failure changed",
  and a check that returns to `ok` as "recovered". An unchanged fault writes
  nothing; a low-space fault compares status and guidance only, since its
  message states a free amount that moves every run. A failing provider that
  is disabled or removed leaves no recovery line: it is no longer checked. Faults are counted as the System view
  counts them: provider checks with the same kind, name, status,
  message and guidance are one fault, its line naming every instance key;
  host and storage checks never merge. A provider line always names its
  instance keys, since two instances may share a name. The run summary reads "N checked, M
  with problems" with M distinct faults.

Every activity line passes the same capture-time redaction as any other
record; download URLs are never logged.

**Activity does not survive a restart.** The decision above stands for
activity lines too: they are a readable account of facts whose durable
record already exists — grabs, imports and removals in acquisition history,
library state in the library tables, jobs in the job store, health in the
latest run's result — so a restart loses the narration, not the evidence.
A durable log would need retention, backup and migration for text that
duplicates those records. Revisit when a household reports needing
pre-restart activity that history and jobs cannot answer, or when task controls
needs a task history the job store does not keep; the durable table stays
the listed alternative and fits behind the same entries route.

`GET /api/v1/diagnostics/entries` pages the buffer newest first (page size 1
to 100, default 50) and filters by minimum level (`info`, `warning`, `error`)
and exact component. The response lists the components present so the client
can offer them as filter choices without guessing.

### Host status and disk space

`GET /api/v1/diagnostics/status` answers the host's
version, start time (`started_at`, from which the client derives uptime), data
directory (the database's directory, which compat `system/status` already
reports as `appData`), Python and SQLite versions, and live disk space. Disk
space reads the data directory and every root folder, and groups locations by
filesystem (`st_dev`): one row per filesystem naming each configured location
on it, with `free_bytes` and `total_bytes`. That follows Sonarr's Disk Space
table (`DiskSpaceService`, one entry per distinct mount of the root folders)
except that Solarr names the configured locations rather than the mount point,
which is what the operator recognizes. Each path is read on its own daemon
thread under the 5-second local check deadline, with at most one read in flight
per path: concurrent requests wait on the same read, so a dead mount holds one
thread however often the page polls. A missing, unreadable or late location is
its own row with null figures, never a guess. `uptime_seconds` is counted on
the host's clock. The read is not a health
check: low space remains the storage and host checks' warning or error, and
nothing here is logged or stored.

### Redaction

Redaction runs **at capture**, before anything is stored in a job document or
the ring buffer, so no read path can return an unredacted value. It applies, in
order:

1. Exact substitution of every stored secret configuration value (fields a
   plugin manifest marks `secret`) across all four plugin kinds, plus the host
   API key. This is the strongest rule: it catches a secret wherever a plugin
   happened to embed it, including in a URL path.
2. URL userinfo (`scheme://user:pass@host`).
3. Query and form parameters whose name is a credential, following Sonarr's
   `CleanseLogMessage` (`apikey`, `api_key`, `token`, `passkey`, `auth`,
   `authkey`, `password`, `passwd`, `secret`, `username`, `user`, `uid`, …).
4. `Authorization: Bearer|Basic …` and `X-Api-Key: …` header values, and
   tracker announce passkeys.

Every match becomes `(removed)`, Sonarr's own marker. When the stored secrets
cannot be read (a locked database), the last set read is used, so a read
failure never drops a secret from rule 1. The stored set is cached and reread
after any plugin-instance write in this process or a change of the API key,
so a secret saved a moment ago is redacted from the next captured record, and
at least every 30 seconds for writes by another process over the same
database. An instance whose plugin is no longer installed cannot have its
fields classified: its stored values count as secrets unless nothing about
them could be one (shorter than eight characters, a boolean word, or a number
of at most ten digits), so `1`, `true` or `torrent` survive in diagnostics.
The accepted cost: such an instance's password shorter than eight characters
or an eight-to-ten-digit numeric PIN is no longer substituted, though the
credential-shaped rules 2-4 still apply to it. A health run that fails before its
checks start stores its error message redacted by the same rules. Home-directory paths are
not redacted, unlike Sonarr: a root-folder path is the operator's own
configuration and the thing a storage check has to name to be actionable.

### Compatibility surfaces

Compat `/system/status` and `/health` are unchanged. Populating upstream's
`health` collection needs upstream's `source` class names, `type` and `wikiUrl`
semantics per check; tools branch on them, so an approximate mapping would be a
compatibility claim nobody has tested. It is left for a separately qualified
slice. The native `GET /api/v1/health` liveness answer is also unchanged.

## Alternatives

- **A durable log table with time-based retention.** Rejected (above): the
  rotating file gives restart survival and download without a
  migration, retention or backup story for diagnostic text.
- **Tracebacks in entries or files.** Rejected 2026-10-10 by the maintainer:
  a traceback carries paths and values the redactor was never shown.
- **A dedicated health-result table.** The job result document already persists
  the latest run durably with no migration.
- **Probing through `adapter_deadlines.call_with_timeout`.** That spawns a
  process per call and requires a picklable adapter; health checks only need a
  bounded wait, not isolation from a plugin's side effects.
- **Redacting at read time.** Rejected: a secret replaced or removed later would
  no longer be known to the redactor while its old value sat in storage.

## Consequences

- The web client gains a System page: check results with timestamp, component,
  status and guidance; a **Run checks** action; and the filtered, paged
  diagnostic log with loading, empty and unavailable states.
- A hung third-party probe can hold one abandoned thread until its own I/O
  ends. The run itself still finishes on time.
- Diagnostic entries, activity lines included, are lost on restart; the health
  results and the records the activity describes are not.
- An unchanged health fault appears once, when it started, not once per run.
- Links: ADR-0018 (plugin lifecycle and probes), ADR-0029 (jobs), ADR-0032
  (localized copy), ADR-0041 (secret handling).
