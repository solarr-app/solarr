"""The check that a build holds the compressed copies and keeps en-XA out of every visit."""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest
from tools.check_frontend_artifact import problem


def _asset(client: Path, name: str, source: str) -> None:
    """An asset and the compressed copies the build writes beside it."""
    (client / "assets" / name).write_text(source, encoding="utf-8")
    (client / "assets" / f"{name}.br").write_bytes(b"brotli")
    (client / "assets" / f"{name}.gz").write_bytes(gzip.compress(source.encode()))


@pytest.fixture
def client(tmp_path: Path) -> Path:
    (tmp_path / "index.html").write_text('<script src="/assets/index.js"></script>')
    (tmp_path / "assets").mkdir()
    _asset(tmp_path, "index.js", 'import("./messages.js")')
    _asset(tmp_path, "messages.js", '"⟦Śàvē⟧"')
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


@pytest.mark.parametrize("text", ['"⟦Śàvē⟧"', r'"\u27E6Save\u27E7"'])
def test_the_en_xa_catalog_in_the_main_file_is_refused(client: Path, text: str) -> None:
    _asset(client, "index.js", text)
    found = problem(client)
    assert found is not None and "every visit downloads" in found and "index.js" in found


@pytest.mark.parametrize(
    "statement", ['import"./messages.js";', 'import{t as e}from"./messages.js";']
)
def test_a_page_that_imports_the_en_xa_catalog_statically_is_refused(
    client: Path, statement: str
) -> None:
    _asset(client, "library.js", statement)
    found = problem(client)
    assert found is not None and found.startswith("library.js imports")


def test_a_build_without_the_en_xa_catalog_is_refused(client: Path) -> None:
    for path in (client / "assets").glob("messages.js*"):
        path.unlink()
    found = problem(client)
    assert found is not None and "no en-XA catalog" in found
