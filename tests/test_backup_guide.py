"""Run the offline recovery instructions verbatim against disposable databases."""

import hashlib
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from solarr.storage.database import migrate

pytestmark = pytest.mark.reads_docs


def _copy(source: Path, destination: Path) -> subprocess.CompletedProcess[str]:
    guide = (Path(__file__).parents[1] / "docs/backup-restore.md").read_text()
    script = guide.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    return subprocess.run(
        [sys.executable, "-", source, destination],
        input=script,
        check=False,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("kind", ["empty", "unrelated", "missing_revision"])
def test_reject_wrong_backup_source(tmp_path: Path, kind: str) -> None:
    source = tmp_path / "source"
    source.touch()
    if kind == "missing_revision":
        migrate(source)
    with closing(sqlite3.connect(source)) as db, db:
        if kind == "unrelated":
            db.execute("create table unrelated(x)")
        elif kind == "missing_revision":
            db.execute("delete from alembic_version")
    assert _copy(source, tmp_path / "backup").returncode != 0


def test_restore_including_committed_wal(tmp_path: Path) -> None:
    source = tmp_path / "source"
    migrate(source)
    with closing(sqlite3.connect(source)) as db:
        db.execute("pragma journal_mode=wal")
        db.execute("pragma wal_checkpoint(truncate)")
        for count in (0, 1):
            if count:
                db.execute(
                    "insert into library_targets(owner,target_key) values ('movie','arrival')"
                )
                db.commit()
                assert Path(f"{source}-wal").stat().st_size > 0
            backup = tmp_path / f"backup-{count}"
            result = _copy(source, backup)
            assert result.returncode == 0, result.stderr
            assert f"titles {count} " in result.stdout
            assert hashlib.sha256(backup.read_bytes()).hexdigest() in result.stdout
            restored = tmp_path / f"restored-{count}"
            assert _copy(backup, restored).returncode == 0
            with closing(sqlite3.connect(restored)) as copy:
                assert copy.execute("select count(*) from library_targets").fetchone() == (count,)
            assert _copy(source, backup).returncode != 0
