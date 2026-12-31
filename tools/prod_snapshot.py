"""Keep a scrubbed copy of the deployed library database for local benchmarks.

``fetch`` takes an online ``.backup`` of the deployed host's database over SSH
(safe while the host runs: the database is in WAL mode), copies it here, scrubs
it and stores it under ``.omc/snapshots/<UTC time>/solarr.db`` with ``latest``
pointing at it. ``scrub`` does the same to a database already on disk.
``path`` prints the latest snapshot.

Scrubbing keeps the library and drops what would let the file act for the
household: plugin configurations (indexer and client credentials) are emptied
and their instances disabled, so nothing opened over a snapshot reaches the
network, and the settings kept from before a plugin changed them are deleted;
compat indexer documents lose secret-named fields; account password
hashes become unusable and sessions are deleted; release download URLs, which
carry tracker passkeys, are replaced; and ``apikey=``-style parameters are
masked in every text column. The result is written with ``VACUUM INTO``, so
freed pages keep nothing of the original, and the tool then checks that no
removed value appears anywhere in the written bytes.

A snapshot is never opened in place: open a copy (see ``copy_snapshot``),
because opening it with the working tree migrates it. Snapshots live under the
ignored ``.omc/`` and are household data — never commit them or quote their
rows in reports; counts and timings are fine.

Stdlib only, so it runs without the workspace environment.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from urllib.parse import parse_qsl, urlsplit

REPOSITORY = Path(__file__).resolve().parent.parent
SNAPSHOTS = REPOSITORY / ".omc" / "snapshots"
HOST_ENV = "SOLARR_SNAPSHOT_HOST"
DEFAULT_REMOTE_DATABASE = "software/solarr/data/solarr.db"
SNAPSHOT_ENV = "SOLARR_SNAPSHOT"

_SECRET_NAME = re.compile(r"(?i)(api[_-]?key|pass(word|key)?|secret|token|cookie|auth)")
# Any parameter whose name carries a credential word: apikey, authkey,
# torrent_pass, rsskey, access_token, sid and the like.
_SECRET_PARAMETER = re.compile(
    r"(?i)([a-z0-9_-]*(?:key|pass|token|secret|auth|sid)[a-z0-9_-]*)=([^&\s\"'<>]+)"
)
_TOKEN = re.compile(r"[A-Za-z0-9]{16,}")
_REMOTE_DIRECTORY = re.compile(r"/[\w./-]*/tmp\.[A-Za-z0-9]+")
_MASK = "scrubbed"


def latest() -> Path | None:
    """The newest snapshot, or the one ``SOLARR_SNAPSHOT`` names."""

    named = os.environ.get(SNAPSHOT_ENV)
    if named and named != "latest":
        path = Path(named)
        return path if path.is_file() else None
    path = SNAPSHOTS / "latest" / "solarr.db"
    return path if path.is_file() else None


def copy_snapshot(snapshot: Path, directory: Path) -> Path:
    """A private copy to open, so migrations and writes never touch the snapshot."""

    target = directory / "solarr.db"
    shutil.copyfile(snapshot, target)
    return target


def _tables(connection: sqlite3.Connection) -> set[str]:
    return {
        name
        for (name,) in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _redact_document(value: object, removed: set[str]) -> object:
    """A JSON value with every secret-named entry blanked, recording what was cut."""

    if isinstance(value, dict):
        document = cast(dict[str, object], value)
        named = document.get("name")
        result: dict[str, object] = {}
        for key, entry in document.items():
            secret = bool(_SECRET_NAME.search(key)) or (
                key == "value" and isinstance(named, str) and bool(_SECRET_NAME.search(named))
            )
            if secret and isinstance(entry, str) and entry:
                removed.add(entry)
                result[key] = _MASK
            else:
                result[key] = _redact_document(entry, removed)
        return result
    if isinstance(value, list):
        return [_redact_document(entry, removed) for entry in cast(list[object], value)]
    return value


def _identifiers(connection: sqlite3.Connection, tables: set[str]) -> set[str]:
    """Download identifiers the library records, compared case-insensitively."""

    columns = (("acquisitions", "handle"), ("release_blocklist", "info_hash"))
    found: set[str] = set()
    for table, column in columns:
        if table in tables:
            for (value,) in connection.execute(
                f'SELECT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL'
            ):
                found.update((value, value.lower(), value.upper()))
    return found


def _url_parts(url: str) -> set[str]:
    """A download URL's query values and long path segments, which may be passkeys.

    Recorded beside the whole URL so the byte check also catches a copy of the
    URL that differs from it, such as one already partly masked.
    """

    # Only token-shaped parts: a release name in the path or query is library
    # data that other rows repeat, and replacing it would alter them.
    parts = urlsplit(url)
    candidates = [value for _, value in parse_qsl(parts.query)]
    candidates += parts.path.split("/")
    return {value for value in candidates if _TOKEN.fullmatch(value)}


def scrub(source: Path, destination: Path) -> dict[str, int]:
    """Write a scrubbed copy of ``source`` to ``destination``; counts what changed."""

    removed: set[str] = set()
    counts: dict[str, int] = {}
    with tempfile.TemporaryDirectory() as work:
        working = Path(work) / "working.db"
        # The backup API rather than a file copy, so committed pages still in
        # a live database's write-ahead log come along.
        reading = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        connection = sqlite3.connect(working)
        try:
            reading.backup(connection)
        finally:
            reading.close()
        try:
            connection.execute("PRAGMA secure_delete = ON")
            tables = _tables(connection)
            if "plugin_instances" in tables:
                for (configuration,) in connection.execute(
                    "SELECT configuration_json FROM plugin_instances"
                ):
                    # Emptied whole, but only its secret-named values are
                    # checked for: URLs and categories recur in other tables.
                    _redact_document(json.loads(configuration), removed)
                counts["plugin_instances"] = connection.execute(
                    "UPDATE plugin_instances SET configuration_json = '{}', enabled = 0"
                ).rowcount
            if "plugin_configuration_history" in tables:
                # Settings kept from before a plugin changed them: the same
                # credentials, deleted rather than emptied.
                for (configuration,) in connection.execute(
                    "SELECT configuration_json FROM plugin_configuration_history"
                ):
                    _redact_document(json.loads(configuration), removed)
                counts["plugin_configuration_history"] = connection.execute(
                    "DELETE FROM plugin_configuration_history"
                ).rowcount
            if "compat_indexer_resources" in tables:
                rows = connection.execute(
                    "SELECT id, document_json FROM compat_indexer_resources"
                ).fetchall()
                for identifier, document in rows:
                    redacted = _redact_document(json.loads(document), removed)
                    connection.execute(
                        "UPDATE compat_indexer_resources SET document_json = ? WHERE id = ?",
                        (json.dumps(redacted), identifier),
                    )
                counts["compat_indexer_resources"] = len(rows)
            if "users" in tables:
                columns = {row[1] for row in connection.execute('PRAGMA table_info("users")')}
                removed.update(
                    hashed
                    for (hashed,) in connection.execute(
                        "SELECT password_hash FROM users WHERE password_hash IS NOT NULL"
                    )
                )
                counts["users"] = connection.execute(
                    "UPDATE users SET password_hash = '!scrubbed' WHERE password_hash IS NOT NULL"
                ).rowcount
                if "external_user_id" in columns:
                    removed.update(
                        ext_id
                        for (ext_id,) in connection.execute(
                            "SELECT external_user_id FROM users WHERE external_user_id IS NOT NULL"
                        )
                    )
                    connection.execute(
                        "UPDATE users SET external_user_id = 'scrubbed-' || id"
                        " WHERE external_user_id IS NOT NULL"
                    )
            if "user_sessions" in tables:
                removed.update(
                    digest
                    for (digest,) in connection.execute("SELECT token_digest FROM user_sessions")
                )
                counts["user_sessions"] = connection.execute("DELETE FROM user_sessions").rowcount
            if "acquisitions" in tables:
                # A download's guid or info hash also identifies it to the
                # client (handle, blocklisted hash): library facts a read groups
                # by, kept even when a download URL carries them.
                identifiers = _identifiers(connection, tables)
                for (url,) in connection.execute(
                    "SELECT release_download_url FROM acquisitions"
                    " WHERE release_download_url IS NOT NULL"
                ):
                    removed.add(url)
                    removed.update(_url_parts(url) - identifiers)
                counts["release_download_urls"] = connection.execute(
                    "UPDATE acquisitions SET release_download_url ="
                    " 'https://scrubbed.invalid/acquisition/' || id"
                    " WHERE release_download_url IS NOT NULL"
                ).rowcount
            counts["replaced_copies"] = _replace_removed(connection, tables, removed)
            counts["masked_parameters"] = _mask_parameters(connection, tables, removed)
            connection.commit()
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            destination.unlink(missing_ok=True)
            connection.execute("VACUUM INTO ?", (str(destination),))
            destination.chmod(0o600)
        finally:
            connection.close()
    _check_scrubbed(destination, removed)
    return counts


def _text_columns(connection: sqlite3.Connection, tables: set[str]) -> list[tuple[str, str]]:
    columns: list[tuple[str, str]] = []
    for table in sorted(tables):
        for row in connection.execute(f'PRAGMA table_info("{table}")'):
            name: str = row[1]
            kind: str = row[2].upper()
            if kind in {"TEXT", ""} or "CHAR" in kind:
                columns.append((table, name))
    return columns


def _replace_removed(connection: sqlite3.Connection, tables: set[str], removed: set[str]) -> int:
    """Replace every copy of a removed value, wherever another row repeated it.

    A failure message can quote a download URL verbatim; masking its
    parameters alone would leave the rest of it, passkey path included.
    Download URLs and credentials are not library data, and the token-shaped
    URL parts recorded exclude download identifiers, so replacing copies
    changes nothing a read shows.
    """

    replaced = 0
    values = sorted((value for value in removed if len(value) >= 8), key=len, reverse=True)
    for table, column in _text_columns(connection, tables):
        for value in values:
            replaced += connection.execute(
                f'UPDATE "{table}" SET "{column}" = replace("{column}", ?, ?)'
                f' WHERE instr("{column}", ?) > 0',
                (value, _MASK, value),
            ).rowcount
    return replaced


def _mask_parameters(connection: sqlite3.Connection, tables: set[str], removed: set[str]) -> int:
    """Mask credential-named parameters in every text value, such as logged URLs."""

    masked = 0
    for table, column in _text_columns(connection, tables):
        rows = connection.execute(
            f'SELECT rowid, "{column}" FROM "{table}" WHERE "{column}" LIKE \'%=%\''
        ).fetchall()
        for rowid, value in rows:
            if not isinstance(value, str):
                continue
            for match in _SECRET_PARAMETER.finditer(value):
                if match.group(2) != _MASK:
                    removed.add(match.group(2))
            replaced = _SECRET_PARAMETER.sub(lambda found: f"{found.group(1)}={_MASK}", value)
            if replaced != value:
                connection.execute(
                    f'UPDATE "{table}" SET "{column}" = ? WHERE rowid = ?', (replaced, rowid)
                )
                masked += 1
    return masked


def _check_scrubbed(destination: Path, removed: set[str]) -> None:
    """Refuse a snapshot whose bytes still hold any value scrubbing removed."""

    content = destination.read_bytes()
    # Short values ("1", "true", a port) are configuration noise, not secrets,
    # and would match unrelated bytes anywhere in the file.
    leaked = [value for value in removed if len(value) >= 8 and value.encode() in content]
    if leaked:
        destination.unlink()
        raise SystemExit(f"scrub check failed: {len(leaked)} removed value(s) still present")


def _fetch(host: str, remote_database: str) -> Path:
    # The unscrubbed backup holds every credential, so a failed backup removes
    # its directory before reporting, and only a validated path is copied or
    # removed (a login banner can precede the echoed one).
    script = (
        "set -e; umask 077; t=$(mktemp -d); "
        f'if ! sqlite3 {shlex.quote(remote_database)} ".backup $t/solarr.db"; '
        'then rm -rf "$t"; exit 1; fi; echo "$t"'
    )
    output = subprocess.run(
        ["ssh", "--", host, script], check=True, capture_output=True, text=True
    ).stdout.splitlines()
    remote = output[-1].strip() if output else ""
    if not _REMOTE_DIRECTORY.fullmatch(remote):
        raise SystemExit("unexpected remote backup directory; nothing copied")
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    destination = SNAPSHOTS / stamp / "solarr.db"
    try:
        with tempfile.TemporaryDirectory() as work:
            raw = Path(work) / "raw.db"
            subprocess.run(["scp", "-q", "--", f"{host}:{remote}/solarr.db", str(raw)], check=True)
            counts = scrub(raw, destination)
    finally:
        subprocess.run(["ssh", "--", host, f"rm -rf {shlex.quote(remote)}"], check=False)
    _report(destination, counts)
    _point_latest(destination)
    return destination


def _point_latest(destination: Path) -> None:
    link = SNAPSHOTS / "latest"
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(destination.parent.name)


def _report(destination: Path, counts: dict[str, int]) -> None:
    connection = sqlite3.connect(f"file:{destination}?mode=ro", uri=True)
    try:
        tables = _tables(connection)
        sizes = {
            table: connection.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
            for table in ("library_targets", "media_items", "item_files", "acquisitions")
            if table in tables
        }
        integrity: str = connection.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        connection.close()
    print(
        json.dumps(
            {
                "snapshot": str(destination),
                "integrity": integrity,
                "rows": sizes,
                "scrubbed": counts,
            },
            indent=2,
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    actions = parser.add_subparsers(dest="action", required=True)
    fetch = actions.add_parser("fetch", help="snapshot the deployed database over SSH")
    fetch.add_argument(
        "--host",
        default=os.environ.get(HOST_ENV),
        help=f"SSH host of the deployment (default: ${HOST_ENV})",
    )
    fetch.add_argument("--remote-database", default=DEFAULT_REMOTE_DATABASE)
    scrub_action = actions.add_parser("scrub", help="store a scrubbed copy of a local database")
    scrub_action.add_argument("source", type=Path)
    actions.add_parser("path", help="print the latest snapshot")
    arguments = parser.parse_args(argv)
    if arguments.action == "fetch":
        if not arguments.host:
            parser.error(f"fetch needs --host or the {HOST_ENV} environment variable")
        _fetch(arguments.host, arguments.remote_database)
    elif arguments.action == "scrub":
        stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
        destination = SNAPSHOTS / stamp / "solarr.db"
        _report(destination, scrub(arguments.source, destination))
        _point_latest(destination)
    else:
        path = latest()
        if path is None:
            print("no snapshot; run: uv run tools/prod_snapshot.py fetch", file=sys.stderr)
            return 1
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
