"""Library folders stay readable while the host's own data is private."""

from __future__ import annotations

import os
import stat
import struct
from collections.abc import Iterator
from pathlib import Path

import pytest

from solarr.cli import main
from solarr.files.library_folders import library_umask, make_folders


@pytest.fixture(autouse=True)
def private_process() -> Iterator[None]:
    """The umask ``serve`` runs under."""

    previous = os.umask(0o077)
    try:
        yield
    finally:
        os.umask(previous)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.parametrize(("mask", "mode"), [(0o022, 0o755), (0o002, 0o775), (0o077, 0o700)])
def test_library_folders_take_the_library_umask(tmp_path: Path, mask: int, mode: int) -> None:
    season = tmp_path / "Show" / "Season 01"
    with library_umask(mask):
        made = make_folders(season)

    assert made == [season, season.parent]
    assert (_mode(season), _mode(season.parent)) == (mode, mode)
    # What the host writes for itself meanwhile is still private.
    (tmp_path / "solarr.db").touch()
    assert _mode(tmp_path / "solarr.db") == 0o600


def test_a_folder_already_there_keeps_its_mode_and_a_new_one_its_group_bit(tmp_path: Path) -> None:
    show = tmp_path / "Show"
    show.mkdir()
    show.chmod(0o2750)
    with library_umask(0o022):
        assert make_folders(show / "Season 01") == [show / "Season 01"]

    assert _mode(show) == 0o2750
    assert _mode(show / "Season 01") == 0o2755


def test_a_parents_default_acl_decides_instead_of_the_umask(tmp_path: Path) -> None:
    def entry(tag: int, access: int) -> bytes:
        return struct.pack("<HHI", tag, access, 0xFFFFFFFF)

    # user::rwx, group::r-x, other::---
    acl = struct.pack("<I", 2) + entry(1, 7) + entry(4, 5) + entry(0x20, 0)
    try:
        os.setxattr(tmp_path, "system.posix_acl_default", acl)
    except OSError:
        pytest.skip("this filesystem keeps no ACLs")
    with library_umask(0o022):
        make_folders(tmp_path / "Show")

    assert _mode(tmp_path / "Show") == 0o750


def test_a_filesystem_that_refuses_a_mode_still_gets_its_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise PermissionError("operation not permitted")

    monkeypatch.setattr(os, "chmod", refuse)
    with library_umask(0o022):
        assert make_folders(tmp_path / "Show") == [tmp_path / "Show"]
    assert "kept its private mode" in caplog.text


def test_a_file_where_a_folder_belongs_is_refused(tmp_path: Path) -> None:
    (tmp_path / "Show").touch()
    with pytest.raises(OSError):
        make_folders(tmp_path / "Show")


@pytest.mark.parametrize("value", ["rwx", "888", "1777"])
def test_serve_refuses_a_library_umask_it_cannot_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    value: str,
) -> None:
    monkeypatch.setenv("SOLARR_API_KEY", "secret")
    monkeypatch.setenv("SOLARR_LIBRARY_UMASK", value)

    assert main(["--database", str(tmp_path / "library.db"), "serve"]) != 0
    assert "SOLARR_LIBRARY_UMASK must be an octal umask" in capsys.readouterr().err


@pytest.mark.parametrize(("configured", "mode"), [("", 0o750), ("022", 0o755)])
def test_serve_keeps_its_own_umask_for_the_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, configured: str, mode: int
) -> None:
    """Started under 027, unless ``SOLARR_LIBRARY_UMASK`` says otherwise."""

    import uvicorn

    modes: list[int] = []

    def run(_server: object, *_: object, **__: object) -> None:
        make_folders(tmp_path / "library" / "Show")
        (tmp_path / "private").mkdir()
        modes.extend((_mode(tmp_path / "library" / "Show"), _mode(tmp_path / "private")))

    monkeypatch.setattr(uvicorn.Server, "run", run)
    monkeypatch.setenv("SOLARR_API_KEY", "secret")
    monkeypatch.setenv("SOLARR_LIBRARY_UMASK", configured)
    os.umask(0o027)

    assert main(["--database", str(tmp_path / "library.db"), "serve"]) == 0
    assert modes == [mode, 0o700]
