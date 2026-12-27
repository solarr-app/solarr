"""The check that a frontend build, and so a wheel, holds the compressed copies."""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest
from tools.check_frontend_artifact import problem


@pytest.fixture
def client(tmp_path: Path) -> Path:
    (tmp_path / "index.html").write_text("<!doctype html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/index.js").write_text("let x = 1")
    (tmp_path / "assets/index.js.br").write_bytes(b"brotli")
    (tmp_path / "assets/index.js.gz").write_bytes(gzip.compress(b"let x = 1"))
    return tmp_path


def test_a_complete_build_passes(client: Path) -> None:
    assert problem(client) is None


@pytest.mark.parametrize("missing", ["index.html", "assets/index.js.br", "assets/index.js.gz"])
def test_a_missing_file_is_named(client: Path, missing: str) -> None:
    (client / missing).unlink()
    found = problem(client)
    assert found is not None and Path(missing).name in found


def test_a_build_without_assets_fails(client: Path) -> None:
    for path in (client / "assets").iterdir():
        path.unlink()
    assert problem(client) == "frontend build did not produce any client assets"


def test_a_copy_of_other_contents_fails(client: Path) -> None:
    (client / "assets/index.js").write_text("let x = 2")
    assert problem(client) == "index.js.gz does not hold index.js"
