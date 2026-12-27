"""The check that the built web client is whole and keeps en-XA out of every visit."""

from __future__ import annotations

from pathlib import Path

import pytest
from tools.check_frontend_artifact import problem


def _client(root: Path, *, main: str, catalog: str | None) -> Path:
    assets = root / "assets"
    assets.mkdir()
    (root / "index.html").write_text('<script type="module" src="/assets/index-a.js"></script>')
    (assets / "index-a.js").write_text(main, encoding="utf-8")
    if catalog is not None:
        (assets / "messages-b.js").write_text(catalog, encoding="utf-8")
    return root


def test_a_catalog_in_its_own_file_passes(tmp_path: Path) -> None:
    client = _client(tmp_path, main='import("./messages-b.js")', catalog='"⟦Śàvē⟧"')
    assert problem(client) is None


@pytest.mark.parametrize("text", ['"⟦Śàvē⟧"', r'"\u27E6Save\u27E7"'])
def test_a_catalog_in_the_main_file_is_refused(tmp_path: Path, text: str) -> None:
    found = problem(_client(tmp_path, main=text, catalog=None))
    assert found is not None
    assert "index-a.js" in found


@pytest.mark.parametrize(
    "statement", ['import"./messages-b.js";', 'import{t as e}from"./messages-b.js";']
)
def test_a_page_that_imports_the_catalog_statically_is_refused(
    tmp_path: Path, statement: str
) -> None:
    client = _client(tmp_path, main='import("./messages-b.js")', catalog='"⟦Śàvē⟧"')
    (client / "assets" / "library-c.js").write_text(statement, encoding="utf-8")
    found = problem(client)
    assert found is not None
    assert "library-c.js" in found


def test_a_build_without_the_catalog_is_refused(tmp_path: Path) -> None:
    found = problem(_client(tmp_path, main="", catalog=None))
    assert found is not None
    assert "no en-XA catalog" in found


def test_a_missing_build_is_refused(tmp_path: Path) -> None:
    assert problem(tmp_path) is not None
