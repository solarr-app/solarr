# Back up, restore and recover an upgrade

Solarr's SQLite database contains the library records, profiles, custom formats,
configured integrations and their secrets, durable acquisitions and jobs. Treat
the entire database and every backup as a secret. A database backup does not
contain the media files, download-client state, installed plugins, application
binary, the API key or the `SOLARR_API_KEY` environment setting. Back up those
separately. The sibling artwork cache is derived data and can be fetched again.

[Managed plugins](plugins.md#install-a-plugin) are recorded in `plugins.json`, in
the plugin folder (`SOLARR_PLUGINS_DIR`; `/data/plugins` in Docker). It names each
plugin's source, version, commit and exact dependencies. Back it up with the
database. Backing up the install folders beside it as well saves rebuilding them, which
needs each plugin's source and package index. Copy it with
`docker compose cp solarr:/data/plugins/plugins.json backups/`. A plugin added from
a folder of your own can only be rebuilt from that folder, so back up your own
plugin sources too.

When Solarr starts and a plugin's install folder was not restored, it rebuilds the
plugin at its recorded version: from the commit recorded for a git source, or from your
own folder if it still has the contents it was installed from. A plugin holding compiled
code is rebuilt only on the Python it was installed for; after a Python change, restore
its folder or remove the plugin and add it again. A plugin that cannot be rebuilt is
named by the *Plugins* health check with the command to run. Its saved connections are
kept.

The API key the host generated lives in `config.toml` beside the database
(ADR-0066), mode 0600. Copy it with the backup and restore it beside the
restored database, keeping its mode (`install -m 600 config.toml DEST/`). A
host restored without it generates a new key on start, and every connected
app (Prowlarr, Seerr, the CLI) then needs the new key. A host whose key is set
by `SOLARR_API_KEY` does not read the file for its key.

This is an offline procedure. Stop the Solarr host using its deployment's
service manager and wait for it to exit. Do not run a direct-database Solarr CLI
command to inspect the old database before taking the backup: those commands
can migrate it. Solarr's ownership lease prevents concurrent application owners;
it is not a replacement for stopping the service for this procedure.

## Create a consistent backup

Record the running application artifact, its checksum and source/release
identity. Retain its matching dependencies or container image for rollback.
The package version alone does not identify a build made between releases.
Keep deployment configuration and the API key (`config.toml`, or the
`SOLARR_API_KEY` setting) in separate protected storage; do not paste secrets
into an evidence report or shell history.

Create a private backup directory (`0700`) and use this command with an existing
source and a **new** destination path. It opens the source read-only, uses
SQLite's backup API, validates the copy and refuses to overwrite a destination.
This also works when committed data remains in a WAL; copying only the main
database file with `cp` does not provide that guarantee.

```sh
umask 077
python3 - /path/to/stopped-solarr.db /private/backups/pre-upgrade.db <<'PY'
from contextlib import closing
from pathlib import Path
import hashlib
import os
import sqlite3
import sys

source, destination = map(Path, sys.argv[1:])
# Atomic exclusive creation prevents an existing backup from being replaced.
descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
os.close(descriptor)
try:
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            revision = src.execute('SELECT version_num FROM alembic_version').fetchall()
            if len(revision) != 1 or not revision[0][0]:
                raise RuntimeError('expected one Solarr schema revision')
            src.backup(dst)
            titles = dst.execute('SELECT count(target_key) FROM library_targets').fetchone()[0]
            items = dst.execute('SELECT count(id) FROM media_items').fetchone()[0]
            if dst.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise RuntimeError('backup integrity check failed')
            if dst.execute('PRAGMA foreign_key_check').fetchall():
                raise RuntimeError('backup foreign-key check failed')
except BaseException:
    # Keep the failed copy for diagnosis, but do not use it as a valid backup.
    print(f'Backup failed; quarantine this incomplete copy: {destination}', file=sys.stderr)
    raise
with destination.open('rb') as backup:
    digest = hashlib.sha256()
    for block in iter(lambda: backup.read(1024 * 1024), b''):
        digest.update(block)
print('SQLite checks passed. Revision', revision[0][0], 'titles', titles, 'items', items)
print('Backup SHA-256', digest.hexdigest())
PY
```

In Docker, run the same script in Solarr's image, replacing its first line. The
database stays in its volume and the backup lands in `./backups`, which uid 1000 must be
able to write to:

```sh
docker compose stop solarr
docker compose run --rm -T -v "$PWD/backups:/backups" solarr \
  python - /data/solarr.db /backups/pre-upgrade.db <<'PY'
```

Copy the key with `docker compose cp solarr:/data/config.toml backups/`.

Require a successful exit and compare the reported revision and counts with
the intended instance before proceeding. An initialized empty library is valid.
Keep the source and backup unchanged. Record the completed backup's SHA-256
and check it again after transfer. A source database file's hash alone omits
committed changes still in the WAL. Do not delete source WAL/SHM files by hand; let SQLite and the stopped
application close their own connections normally.

## Trial restore and upgrade

Use the same backup command with the verified backup as source and a new
isolated database path as destination. Keep the original backup pristine.
Before starting the isolated trial, omit production `config.toml` **and**
remove `SOLARR_API_KEY` from the trial service environment, including inherited
container or service settings. An environment override wins even in a fresh
directory. Let Solarr generate a trial key or supply a distinct trial-only
override. Check authenticated access with that trial key without logging it.
Keep production credentials out of the trial environment.
Start the intended new application artifact against this restored copy;
startup acquires the database lease and runs migrations before serving traffic.
Inspect the resulting schema revision, library, profile assignments, formats,
integration configuration and acquisition/job state through authenticated reads.
API responses must redact integration secrets.

A trial host must not control the real library or external integrations. Use a
network-isolated container/VM and separate fixture media/download directories;
do not mount the original media roots or expose the trial service publicly.
Acquisition reconciliation runs on startup, so starting a restored database
with production credentials and mounts is an active service, not a read-only
validation. A trial without its external services may record fresh connection
diagnostics. Queued/running jobs become interrupted at startup by design.
Compare those lifecycle effects explicitly rather than declaring every changed
row lost or ignoring unexpected changes.

After validating the trial, stop it. Carry out the real upgrade with the old
service stopped, using the retained pre-upgrade backup and recorded new artifact
as the recovery boundary. Check readiness and the required library workflows
before considering the upgrade successful.

## Recover a failed upgrade

If startup or verification fails, stop the new host. Preserve the failed
database and private logs for diagnosis. A failed migration is not guaranteed
to leave a reusable database; do not assume a retry or downgrade will undo it.

Restore the pristine pre-upgrade backup into another **new** path and start the
retained prior application artifact against that copy. Restore `plugins.json` from the
same backup: the prior version then loads the plugin versions it ran before, and
rebuilds any folder it lacks as it starts. Verify its original
schema revision and the same library/configuration/queue checks. Never run the
older binary against the possibly migrated failed database. Do not overwrite
the backup or use Alembic `downgrade` as the operator rollback procedure.

The rollback restores application state to the backup point. It cannot reverse
media or external-service actions that occurred afterward; reconcile those
separately before resuming acquisition. Once recovery is verified, a corrected
upgrade can be tried again from a fresh copy of the same backup.
