"""The wheel build refuses a browser bundle compiled for the wrong prefix."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

_PREFIX = "/user/solarr"


@pytest.fixture
def hook(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    # Hatchling exists only in the isolated build environment; the guard under
    # test never touches the hook base class, so a bare stand-in suffices.
    package = "hatchling.builders.hooks.plugin"
    for name in ("hatchling", "hatchling.builders", "hatchling.builders.hooks", package):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    interface = ModuleType(package + ".interface")
    interface.__dict__["BuildHookInterface"] = object
    monkeypatch.setitem(sys.modules, interface.__name__, interface)
    path = Path(__file__).resolve().parents[1] / "tools/hatch_build.py"
    spec = importlib.util.spec_from_file_location("solarr_hatch_build", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _client(tmp_path: Path, *scripts: str) -> Path:
    assets = tmp_path / "client/assets"
    assets.mkdir(parents=True)
    for number, body in enumerate(scripts):
        (assets / f"chunk-{number}.js").write_text(body)
    (assets / "tokens.css").write_text(f"/* {_PREFIX} */")
    return tmp_path / "client"


def test_a_bundle_compiled_for_the_root_fails_a_prefixed_build(
    hook: ModuleType, tmp_path: Path
) -> None:
    # The Vite+ 1.7 task cache withheld the prefix: scripts compiled for `/`
    # while the post-build rewrite still prefixed the index (and a stylesheet
    # mention does not count, since the router base lives in the scripts).
    client = _client(tmp_path, "function b(e=`/`){return e}", "let x=1")

    with pytest.raises(RuntimeError, match="compiled without the deployment prefix"):
        hook._require_compiled_prefix(client, _PREFIX + "/")


def test_a_bundle_carrying_the_prefix_passes(hook: ModuleType, tmp_path: Path) -> None:
    client = _client(tmp_path, "let x=1", f"function b(e=`{_PREFIX}`){{return e}}")

    hook._require_compiled_prefix(client, _PREFIX)


@pytest.mark.parametrize("base_path", ["", "/"])
def test_a_root_build_needs_no_prefix(hook: ModuleType, tmp_path: Path, base_path: str) -> None:
    client = _client(tmp_path, "function b(e=`/`){return e}")

    hook._require_compiled_prefix(client, base_path)
