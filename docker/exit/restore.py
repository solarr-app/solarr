"""Prove SQLite backup, version upgrade, failed-upgrade recovery, and rollback.

The source must be a copied synthetic Solarr database, never a user database.
Every run works in a new private directory, retains secret-bearing databases and
diagnostic logs there, and writes only digests/counts to its JSON report.
"""

from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PRIOR_REVISION = "0016_target_metadata"
FAILED_UPGRADE_REVISION = "0017_history_recorded"
CURRENT_REVISION = "0018_compat_tags"
API_KEY = "g004-controlled-api-key"
TERMINAL_LIFECYCLE_STATES = {
    "acquisitions": frozenset(("imported", "failed")),
    "jobs": frozenset(("completed", "failed")),
}
SECRET_FIELD_MARKERS = ("api_key", "apikey", "password", "token", "pin", "secret")
CLI_READS = (
    ("movie", "list"),
    ("series", "list"),
    ("quality-profile", "list"),
    ("indexer", "list"),
    ("download-client", "list"),
    ("acquisition", "list"),
)
INTEGRATION_PATHS = ("indexers", "download-clients", "metadata-providers", "notifiers")


class DrillFailure(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DrillFailure(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def private_file(path: Path, mode: str = "wb") -> Any:
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    if "b" not in mode:
        return os.fdopen(os.open(path, flags, 0o600), mode, encoding="utf-8")
    return os.fdopen(os.open(path, flags, 0o600), mode)


def read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def backup(source: Path, destination: Path) -> None:
    require(not destination.exists(), f"refusing to overwrite {destination}")
    source_connection = read_only(source)
    destination_connection = sqlite3.connect(destination)
    try:
        source_connection.backup(destination_connection)
    finally:
        destination_connection.close()
        source_connection.close()
    destination.chmod(0o600)


def identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def normalized(value: object) -> object:
    if value is None:
        return {"type": "null"}
    if isinstance(value, bytes):
        return {"type": "blob", "base64": base64.b64encode(value).decode("ascii")}
    if isinstance(value, float):
        return {"type": "float", "repr": repr(value)}
    if isinstance(value, int):
        return {"type": "integer", "value": value}
    if isinstance(value, str):
        return {"type": "text", "value": value}
    raise DrillFailure(f"unsupported SQLite value type: {type(value).__name__}")


def row_digest(rows: Sequence[Sequence[object]]) -> str:
    hashes: list[str] = []
    for row in rows:
        encoded = json.dumps(
            [normalized(value) for value in row],
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
        hashes.append(hashlib.sha256(encoded).hexdigest())
    return hashlib.sha256("\n".join(sorted(hashes)).encode()).hexdigest()


def table_snapshot(
    connection: sqlite3.Connection, table: str, columns: Sequence[str]
) -> dict[str, object]:
    selection = ", ".join(identifier(column) for column in columns)
    rows = connection.execute(f"SELECT {selection} FROM {identifier(table)}").fetchall()
    return {
        "columns": list(columns),
        "row_count": len(rows),
        "row_multiset_sha256": row_digest(rows),
    }


def inspect_database(
    path: Path, projection: Mapping[str, Sequence[str]] | None = None
) -> dict[str, object]:
    connection = read_only(path)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchall()
        foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
        revision_row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        if revision_row is None or not isinstance(revision_row[0], str):
            raise DrillFailure("missing revision")
        revision = revision_row[0]
        if projection is None:
            names = [
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            selected = {
                name: tuple(
                    row[1] for row in connection.execute(f"PRAGMA table_info({identifier(name)})")
                )
                for name in names
            }
        else:
            selected = dict(projection)
        tables = {
            name: table_snapshot(connection, name, columns) for name, columns in selected.items()
        }
        return {
            "revision": revision,
            "integrity_ok": integrity == [("ok",)],
            "foreign_keys_ok": foreign_keys == [],
            "tables": tables,
        }
    finally:
        connection.close()


def projection(state: Mapping[str, object]) -> dict[str, tuple[str, ...]]:
    tables_value = state["tables"]
    if not isinstance(tables_value, dict):
        raise DrillFailure("malformed table state")
    tables = cast(dict[object, object], tables_value)
    result: dict[str, tuple[str, ...]] = {}
    for name_value, table_value in tables.items():
        if name_value == "alembic_version":
            continue
        if not isinstance(name_value, str) or not isinstance(table_value, dict):
            raise DrillFailure("malformed table state")
        table = cast(dict[object, object], table_value)
        columns_value = table.get("columns")
        if not isinstance(columns_value, list):
            raise DrillFailure(f"malformed column state for {name_value}")
        columns: list[str] = []
        for column_value in cast(list[object], columns_value):
            if not isinstance(column_value, str):
                raise DrillFailure(f"malformed column state for {name_value}")
            columns.append(column_value)
        result[name_value] = tuple(columns)
    return result


def require_preserved(prior: Mapping[str, object], later: Mapping[str, object], label: str) -> None:
    require(prior["integrity_ok"] is True, f"{label}: prior integrity failed")
    require(later["integrity_ok"] is True, f"{label}: integrity failed")
    require(prior["foreign_keys_ok"] is True, f"{label}: prior foreign keys failed")
    require(later["foreign_keys_ok"] is True, f"{label}: foreign keys failed")
    require(prior["tables"] == later["tables"], f"{label}: persisted rows changed")


def run_private(
    command: Sequence[str], directory: Path, label: str, *, timeout: float = 90
) -> subprocess.CompletedProcess[bytes]:
    stdout_path = directory / f"{label}.stdout.log"
    stderr_path = directory / f"{label}.stderr.log"
    with private_file(stdout_path) as stdout, private_file(stderr_path) as stderr:
        result = subprocess.run(
            command,
            cwd=directory,
            env=clean_environment(Path(command[0])),
            stdout=stdout,
            stderr=stderr,
            check=False,
            timeout=timeout,
        )
    return result


def clean_environment(python: Path) -> dict[str, str]:
    environment = dict(os.environ)
    environment.pop("PYTHONPATH", None)
    environment.pop("VIRTUAL_ENV", None)
    environment["PYTHONNOUSERSITE"] = "1"
    environment["SOLARR_API_KEY"] = API_KEY
    environment["PATH"] = os.pathsep.join((str(python.parent), environment.get("PATH", "")))
    return environment


def artifact_probe(python: Path, directory: Path, label: str) -> dict[str, object]:
    script = """
import json
from importlib.metadata import version
from pathlib import Path
from alembic.config import Config
from alembic.script import ScriptDirectory
import solarr
import solarr.storage.database
import solarr_parser
import solarr_plugin_api
config = Config()
config.set_main_option(
    "script_location",
    str(Path(solarr.storage.database.__file__).with_name("migrations")),
)
print(json.dumps({
    "head": ScriptDirectory.from_config(config).get_current_head(),
    "versions": {
        "solarr": version("solarr"),
        "solarr-parser": version("solarr-parser"),
        "solarr-plugin-api": version("solarr-plugin-api"),
    },
    "paths": {
        "solarr": str(Path(solarr.__file__).resolve()),
        "solarr_parser": str(Path(solarr_parser.__file__).resolve()),
        "solarr_plugin_api": str(Path(solarr_plugin_api.__file__).resolve()),
    },
}, sort_keys=True))
"""
    result = subprocess.run(
        [str(python), "-c", script],
        cwd=directory,
        env=clean_environment(python),
        capture_output=True,
        check=False,
        timeout=30,
    )
    require(result.returncode == 0, f"{label} artifact probe failed")
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise DrillFailure(f"{label} artifact probe returned invalid JSON") from error
    require(isinstance(value, dict), f"{label} artifact probe returned wrong shape")
    return value


def downgrade_fixture(python: Path, database: Path, directory: Path) -> None:
    script = """
from pathlib import Path
import sys
from alembic import command
from alembic.config import Config
import solarr.storage.database
database = Path(sys.argv[1])
config = Config()
config.set_main_option(
    "script_location",
    str(Path(solarr.storage.database.__file__).with_name("migrations")),
)
config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")
command.downgrade(config, "0016_target_metadata")
"""
    result = run_private([str(python), "-c", script, str(database)], directory, "fixture-downgrade")
    require(result.returncode == 0, "fixture downgrade failed; inspect private logs")
    database.chmod(0o600)


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def request(server: str, path: str) -> tuple[bytes, object]:
    http_request = Request(f"{server}{path}", headers={"X-Api-Key": API_KEY})
    with urlopen(http_request, timeout=2) as response:
        raw = response.read()
    return raw, json.loads(raw)


class RunningServer:
    def __init__(self, python: Path, database: Path, directory: Path, label: str) -> None:
        require_terminal_fixture(database)
        self.python = python
        self.database = database
        self.directory = directory
        self.label = label
        self.port = free_port()
        self.server = f"http://127.0.0.1:{self.port}"
        self.stdout_path = directory / f"{label}.stdout.log"
        self.stderr_path = directory / f"{label}.stderr.log"
        self._stdout = private_file(self.stdout_path)
        self._stderr = private_file(self.stderr_path)
        self.process = subprocess.Popen(
            [
                str(python),
                "-m",
                "solarr.cli",
                "--database",
                str(database),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
            ],
            cwd=directory,
            env=clean_environment(python),
            stdout=self._stdout,
            stderr=self._stderr,
        )

    def wait_ready(self, timeout: float = 30) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise DrillFailure(f"{self.label} exited before health; inspect private logs")
            try:
                _, payload = request(self.server, "/api/v1/health")
                require(isinstance(payload, dict), f"{self.label}: health returned wrong shape")
                return
            except (HTTPError, URLError, OSError, json.JSONDecodeError):
                time.sleep(0.05)
        raise DrillFailure(f"{self.label} did not become healthy")

    def stop(self) -> int:
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self._stdout.close()
        self._stderr.close()
        return int(self.process.returncode or 0)


def cli_reads(
    python: Path, server: RunningServer, secret_values: Sequence[str]
) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for command in CLI_READS:
        completed = subprocess.run(
            [str(python), "-m", "solarr.cli", "--server", server.server, *command],
            cwd=server.directory,
            env=clean_environment(python),
            capture_output=True,
            check=False,
            timeout=15,
        )
        require(completed.returncode == 0, f"{server.label}: CLI {' '.join(command)} failed")
        combined = completed.stdout + completed.stderr
        require(
            all(secret.encode() not in combined for secret in secret_values),
            f"{server.label}: CLI exposed a stored secret",
        )
        json.loads(completed.stdout)
        results.append(
            {
                "command": list(command),
                "return_code": completed.returncode,
                "stdout_bytes": len(completed.stdout),
                "stdout_sha256": hashlib.sha256(completed.stdout).hexdigest(),
                "stderr_bytes": len(completed.stderr),
                "stderr_sha256": hashlib.sha256(completed.stderr).hexdigest(),
            }
        )
    return results


def stored_secrets(database: Path) -> tuple[dict[str, tuple[str, ...]], tuple[str, ...]]:
    keys: dict[str, tuple[str, ...]] = {}
    values: list[str] = []
    connection = read_only(database)
    try:
        rows = connection.execute(
            "SELECT instance_key, configuration_json FROM plugin_instances ORDER BY id"
        ).fetchall()
    finally:
        connection.close()
    for instance_key, raw in rows:
        configuration = json.loads(raw)
        require(isinstance(configuration, dict), "stored plugin configuration is malformed")
        secret_keys = tuple(
            key
            for key, value in configuration.items()
            if isinstance(key, str)
            and isinstance(value, str)
            and any(marker in key.lower() for marker in SECRET_FIELD_MARKERS)
        )
        keys[instance_key] = secret_keys
        values.extend(configuration[key] for key in secret_keys if configuration[key])
    return keys, tuple(values)


def lifecycle_counts(database: Path) -> dict[str, dict[str, int]]:
    connection = read_only(database)
    try:
        return {
            table: {
                str(state): int(count)
                for state, count in connection.execute(
                    f"SELECT state, COUNT(*) FROM {identifier(table)} GROUP BY state ORDER BY state"
                )
            }
            for table in ("acquisitions", "jobs")
        }
    finally:
        connection.close()


def require_terminal_fixture(database: Path) -> dict[str, dict[str, int]]:
    counts = lifecycle_counts(database)
    for table, allowed in TERMINAL_LIFECYCLE_STATES.items():
        active = sorted(set(counts[table]) - allowed)
        require(
            not active,
            f"refusing to start a server with active {table} states: {', '.join(active)}",
        )
    return counts


def verify_live(
    python: Path,
    server: RunningServer,
    secret_keys: Mapping[str, Sequence[str]],
    secret_values: Sequence[str],
) -> dict[str, object]:
    api_results: list[dict[str, object]] = []
    for path in INTEGRATION_PATHS:
        raw, payload = request(server.server, f"/api/v1/{path}")
        if not isinstance(payload, list):
            raise DrillFailure(f"{server.label}: {path} returned wrong shape")
        instances = cast(list[object], payload)
        require(
            all(secret.encode() not in raw for secret in secret_values),
            f"{server.label}: {path} exposed a stored secret",
        )
        for instance_value in instances:
            if not isinstance(instance_value, dict):
                raise DrillFailure(f"{server.label}: malformed integration")
            instance = cast(dict[object, object], instance_value)
            configured = instance.get("configuration")
            if not isinstance(configured, dict):
                raise DrillFailure(f"{server.label}: missing configuration")
            configured_values = cast(dict[object, object], configured)
            for key in secret_keys.get(str(instance.get("key")), ()):
                require(
                    configured_values.get(key) == "********",
                    f"{server.label}: secret not redacted",
                )
        api_results.append(
            {
                "path": path,
                "count": len(instances),
                "response_sha256": hashlib.sha256(raw).hexdigest(),
            }
        )
    queue_raw, queue = request(server.server, "/api/v1/acquisitions")
    if not isinstance(queue, list):
        raise DrillFailure(f"{server.label}: queue returned wrong shape")
    queue_items = cast(list[object], queue)
    require(
        all(secret.encode() not in queue_raw for secret in secret_values), "queue exposed secret"
    )
    return {
        "api_reads": api_results,
        "queue_count": len(queue_items),
        "queue_response_sha256": hashlib.sha256(queue_raw).hexdigest(),
        "cli_reads": cli_reads(python, server, secret_values),
    }


def start_and_verify(
    python: Path,
    database: Path,
    directory: Path,
    label: str,
    expected_revision: str,
    prior: Mapping[str, object],
    common_projection: Mapping[str, Sequence[str]],
    secret_keys: Mapping[str, Sequence[str]],
    secret_values: Sequence[str],
) -> tuple[dict[str, object], dict[str, object]]:
    server = RunningServer(python, database, directory, label)
    try:
        server.wait_ready()
        live = verify_live(python, server, secret_keys, secret_values)
    finally:
        return_code = server.stop()
    require(return_code == 0, f"{label}: server did not stop cleanly")
    state = inspect_database(database, common_projection)
    require(state["revision"] == expected_revision, f"{label}: wrong revision")
    require_preserved(prior, state, label)
    return live, state


def inject_failure(database: Path) -> None:
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE compat_tags (id INTEGER PRIMARY KEY)")
    database.chmod(0o600)


def require_expected_failure(stderr: bytes) -> None:
    expected_markers = (
        b"0018_compat_tags.py",
        b"table compat_tags already exists",
        b"CREATE TABLE compat_tags",
    )
    require(
        all(marker in stderr for marker in expected_markers),
        "controlled failure did not originate from the expected 0018 compat_tags collision",
    )


def require_failed_start(python: Path, database: Path, directory: Path) -> dict[str, object]:
    server = RunningServer(python, database, directory, "controlled-failure")
    healthy = False
    deadline = time.monotonic() + 30
    try:
        while time.monotonic() < deadline:
            code = server.process.poll()
            if code is not None:
                require(code != 0, "controlled migration failure exited successfully")
                break
            try:
                request(server.server, "/api/v1/health")
                healthy = True
                break
            except (HTTPError, URLError, OSError, json.JSONDecodeError):
                time.sleep(0.05)
        else:
            raise DrillFailure("controlled migration failure did not terminate")
    finally:
        return_code = server.stop()
    require(not healthy, "controlled migration failure became healthy")
    require(return_code != 0, "controlled migration failure returned zero")
    stderr = server.stderr_path.read_bytes()
    require_expected_failure(stderr)
    lock_path = database.with_suffix(database.suffix + ".lock")
    with lock_path.open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise DrillFailure(
                "controlled migration failure retained the database lease"
            ) from error
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return {
        "return_code": return_code,
        "healthy": healthy,
        "lease_released": True,
        "expected_failure_markers_verified": True,
        "stderr_sha256": hashlib.sha256(stderr).hexdigest(),
    }


def legacy_upgrade_assertions(database: Path, expected_revision: str) -> dict[str, object]:
    connection = read_only(database)
    try:
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        history_columns = [
            row[1] for row in connection.execute("PRAGMA table_info(acquisition_history)")
        ]
        has_tags = connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='compat_tags'"
        ).fetchone()
        require(revision == (expected_revision,), "legacy assertion found wrong revision")
        if expected_revision == PRIOR_REVISION:
            require("recorded" not in history_columns, "prior database has recorded column")
            require(has_tags == (0,), "prior database has compatibility tags table")
            return {"revision": expected_revision, "recorded_column": False, "compat_tags": False}
        require("recorded" in history_columns, "upgrade did not add recorded column")
        non_null = connection.execute(
            "SELECT COUNT(*) FROM acquisition_history WHERE recorded IS NOT NULL"
        ).fetchone()
        tags = connection.execute("SELECT COUNT(*) FROM compat_tags").fetchone()
        require(non_null == (0,), "upgrade invented timestamps for legacy history")
        require(tags == (0,), "upgrade invented compatibility tags")
        return {
            "revision": expected_revision,
            "recorded_column": True,
            "legacy_recorded_non_null": 0,
            "compat_tag_count": 0,
        }
    finally:
        connection.close()


def retain_sidecars(directory: Path) -> list[dict[str, object]]:
    retained: list[dict[str, object]] = []
    for path in sorted(directory.iterdir()):
        if path.name.endswith(("-wal", "-shm", ".lock")):
            path.chmod(0o600)
            retained.append({"name": path.name, "size_bytes": path.stat().st_size})
    return retained


def output_directory(value: str | None) -> Path:
    if value is None:
        directory = Path(tempfile.mkdtemp(prefix="solarr-restore-drill-"))
    else:
        directory = Path(value).resolve()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(not any(directory.iterdir()), f"output directory is not empty: {directory}")
    directory.chmod(0o700)
    return directory


def main() -> int:
    if not __debug__:
        raise RuntimeError("restore verification requires assertions; do not use Python -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--prior-python", type=Path, required=True)
    parser.add_argument("--current-python", type=Path, required=True)
    parser.add_argument("--output")
    arguments = parser.parse_args()
    source = arguments.source.resolve()
    # Preserve the venv path. Resolving its Python symlink would make CPython
    # discover the base installation instead of the isolated artifact runtime.
    prior_python = arguments.prior_python.expanduser().absolute()
    current_python = arguments.current_python.expanduser().absolute()
    require(source.is_file(), f"source is not a file: {source}")
    require(prior_python.is_file(), f"prior Python is not a file: {prior_python}")
    require(current_python.is_file(), f"current Python is not a file: {current_python}")
    directory = output_directory(arguments.output)
    report_path = directory / "report.json"
    report: dict[str, Any] = {"status": "running", "output": str(directory)}
    source_hash = sha256(source)

    try:
        prior_artifact = artifact_probe(prior_python, directory, "prior")
        current_artifact = artifact_probe(current_python, directory, "current")
        require(prior_artifact["head"] == PRIOR_REVISION, "prior artifact has wrong migration head")
        require(
            current_artifact["head"] == CURRENT_REVISION,
            "current artifact has wrong migration head",
        )

        fixture = directory / "prior-source.db"
        backup(source, fixture)
        downgrade_fixture(current_python, fixture, directory)
        prior_state = inspect_database(fixture)
        require(prior_state["revision"] == PRIOR_REVISION, "fixture is not at prior revision")
        require(prior_state["integrity_ok"] is True, "prior fixture integrity failed")
        require(prior_state["foreign_keys_ok"] is True, "prior fixture foreign keys failed")
        legacy_upgrade_assertions(fixture, PRIOR_REVISION)
        common_projection = projection(prior_state)
        projected_prior = inspect_database(fixture, common_projection)
        secret_keys, secret_values = stored_secrets(fixture)
        require(bool(secret_values), "fixture has no stored secret to verify")
        baseline_lifecycle = lifecycle_counts(fixture)

        pristine = directory / "prior-backup.db"
        backup(fixture, pristine)
        pristine_hash = sha256(pristine)

        upgraded = directory / "upgraded.db"
        backup(pristine, upgraded)
        upgraded_live, upgraded_state = start_and_verify(
            current_python,
            upgraded,
            directory,
            "current-upgrade",
            CURRENT_REVISION,
            projected_prior,
            common_projection,
            secret_keys,
            secret_values,
        )
        upgraded_legacy = legacy_upgrade_assertions(upgraded, CURRENT_REVISION)

        failed = directory / "failed-upgrade.quarantined.db"
        backup(pristine, failed)
        inject_failure(failed)
        failure = require_failed_start(current_python, failed, directory)
        failure_state = inspect_database(failed)
        require(failure_state["integrity_ok"] is True, "failed target is corrupt")
        require(
            failure_state["revision"] == FAILED_UPGRADE_REVISION,
            "controlled failure did not stop after migration 0017",
        )
        failed_wal = failed.with_name(failed.name + "-wal")
        require(
            failed_wal.is_file() and failed_wal.stat().st_size > 0,
            "failed target has no retained WAL containing its partial migration",
        )
        require(sha256(pristine) == pristine_hash, "failed upgrade changed pristine backup")

        rollback = directory / "rollback.db"
        backup(pristine, rollback)
        rollback_live, rollback_state = start_and_verify(
            prior_python,
            rollback,
            directory,
            "prior-rollback",
            PRIOR_REVISION,
            projected_prior,
            common_projection,
            secret_keys,
            secret_values,
        )
        rollback_legacy = legacy_upgrade_assertions(rollback, PRIOR_REVISION)

        retry = directory / "retry-upgrade.db"
        backup(pristine, retry)
        retry_live, retry_state = start_and_verify(
            current_python,
            retry,
            directory,
            "current-retry",
            CURRENT_REVISION,
            projected_prior,
            common_projection,
            secret_keys,
            secret_values,
        )
        retry_legacy = legacy_upgrade_assertions(retry, CURRENT_REVISION)

        require(sha256(source) == source_hash, "drill changed source database")
        require(sha256(pristine) == pristine_hash, "drill changed pristine backup")
        for database in directory.glob("*.db"):
            database.chmod(0o600)
        retained_sidecars = retain_sidecars(directory)
        report.update(
            {
                "status": "passed",
                "source": {
                    "path": str(source),
                    "sha256_before": source_hash,
                    "sha256_after": sha256(source),
                    "unchanged": True,
                },
                "artifacts": {"prior": prior_artifact, "current": current_artifact},
                "backup": {
                    "path": str(pristine),
                    "sha256_before": pristine_hash,
                    "sha256_after": sha256(pristine),
                    "unchanged": True,
                },
                "prior_state": projected_prior,
                "secret_assertions": {
                    "stored_secret_count": len(secret_values),
                    "stored_secret_values_reported": False,
                    "api_and_cli_redaction_verified": True,
                },
                "baseline_lifecycle": {
                    "state_counts": baseline_lifecycle,
                    "allowed_terminal_states": {
                        table: sorted(states) for table, states in TERMINAL_LIFECYCLE_STATES.items()
                    },
                    "in_flight_recovery_proven": False,
                    "note": "this fixture contains terminal work; G003 separately proves in-flight recovery",
                },
                "upgrade": {
                    "live": upgraded_live,
                    "state": upgraded_state,
                    "migration": upgraded_legacy,
                },
                "controlled_failure": {
                    **failure,
                    "database": str(failed),
                    "quarantined": True,
                    "integrity_ok": True,
                    "revision_after_failure": failure_state["revision"],
                    "bundle": {
                        "database": str(failed),
                        "wal": str(failed_wal),
                        "wal_size_bytes": failed_wal.stat().st_size,
                    },
                    "logs": [
                        str(directory / "controlled-failure.stdout.log"),
                        str(directory / "controlled-failure.stderr.log"),
                    ],
                },
                "rollback": {
                    "live": rollback_live,
                    "state": rollback_state,
                    "migration": rollback_legacy,
                },
                "retry": {
                    "live": retry_live,
                    "state": retry_state,
                    "migration": retry_legacy,
                },
                "sidecars": {
                    "retained_private": retained_sidecars,
                    "note": "SQLite sidecars are part of each retained database bundle",
                },
                "scope": {
                    "database_contains_plugin_secrets": True,
                    "media_files_included": False,
                    "external_service_state_included": False,
                    "installed_plugin_code_included": False,
                    "artwork_cache_included": False,
                },
            }
        )
    except Exception as error:
        report["status"] = "failed"
        report["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        with private_file(report_path, "w") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
            handle.write("\n")
        for path in directory.iterdir():
            if path.is_file():
                path.chmod(0o600)
        print(f"restore drill {report['status']}: {report_path}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (DrillFailure, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(f"restore drill failed: {error}", file=sys.stderr)
        raise SystemExit(1) from None
