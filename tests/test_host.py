from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from solarr.host import DatabaseLease, DatabaseOwnedError, WriteCoordinator


def test_database_lease_rejects_a_competing_owner_and_recovers_after_close(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    first = DatabaseLease(database).acquire()
    try:
        with pytest.raises(DatabaseOwnedError, match="owned"):
            DatabaseLease(database).acquire()
    finally:
        first.close()

    DatabaseLease(database).acquire().close()


def test_database_lease_recovers_after_abrupt_process_death(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    program = (
        "import os; from pathlib import Path; "
        "from solarr.host import DatabaseLease; "
        f"DatabaseLease(Path({str(database)!r})).acquire(); os._exit(0)"
    )
    result = subprocess.run((sys.executable, "-c", program), check=False)

    assert result.returncode == 0
    DatabaseLease(database).acquire().close()


def test_failed_write_does_not_poison_the_coordinator() -> None:
    coordinator = WriteCoordinator()

    with pytest.raises(RuntimeError, match="failed"):
        coordinator.run(lambda: (_ for _ in ()).throw(RuntimeError("failed")))

    assert coordinator.run(lambda: "later write") == "later write"
