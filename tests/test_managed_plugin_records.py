import json
import os
import stat
from dataclasses import replace
from pathlib import Path

import pytest

from solarr.managed_plugins.records import (
    Install,
    ManagedPlugin,
    PluginListError,
    folder_name,
    locked,
    plugins_root,
    read_list,
    site,
    write_list,
)


def _install(**changes: object) -> Install:
    base = Install(
        source="https://example.org/x.git#subdirectory=pkg",
        ref=None,
        version="1.2.0",
        identity="4be1f0c93a7d2e58",
        folder="solarr-ntfy/1.2.0-4be1f0c93a7d2e58",
        python="cp312",
        platform="linux-x86_64",
        compiled=False,
        lock="httpx==0.28.1 --hash=sha256:abc\n",
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def test_round_trip(tmp_path: Path) -> None:
    plugins = {
        "solarr-ntfy": ManagedPlugin("solarr-ntfy", _install(ref="v1"), _install(version="1.1.0")),
        "other": ManagedPlugin("other", _install(compiled=True)),
    }
    write_list(tmp_path, plugins)
    assert read_list(tmp_path) == plugins


def test_absent_list_is_empty(tmp_path: Path) -> None:
    assert read_list(tmp_path) == {}


def test_file_mode_is_private(tmp_path: Path) -> None:
    write_list(tmp_path, {})
    assert stat.S_IMODE((tmp_path / "plugins.json").stat().st_mode) == 0o600


def test_plugins_root(tmp_path: Path) -> None:
    assert plugins_root({}) is None
    assert plugins_root({"SOLARR_PLUGINS_DIR": ""}) is None
    assert plugins_root({"SOLARR_PLUGINS_DIR": str(tmp_path)}) == tmp_path


@pytest.mark.parametrize("value", ["plugins", "./plugins", "~/plugins"])
def test_a_relative_plugins_root_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="SOLARR_PLUGINS_DIR must be an absolute path"):
        plugins_root({"SOLARR_PLUGINS_DIR": value})


def test_site_is_inside_the_install_folder(tmp_path: Path) -> None:
    assert site(tmp_path, _install()) == tmp_path / "solarr-ntfy/1.2.0-4be1f0c93a7d2e58" / "site"


ARGUMENTS = ("1.2.0", "abc", "cp312", "linux-x86_64", "lock text")


def test_folder_name_shape_and_sensitivity() -> None:
    name = folder_name(*ARGUMENTS)
    version, digest = name.split("-")
    assert version == "1.2.0"
    assert len(digest) == 16
    int(digest, 16)
    assert folder_name(*ARGUMENTS) == name
    for position in range(5):
        changed = list(ARGUMENTS)
        changed[position] += "x"
        assert folder_name(*changed) != name


def test_folder_name_separates_adjacent_arguments() -> None:
    assert folder_name("1", "ab", "c", "p", "l") != folder_name("1", "a", "bc", "p", "l")


def test_second_lock_is_refused(tmp_path: Path) -> None:
    with (
        locked(tmp_path),
        pytest.raises(PluginListError, match="another plugin command is running"),
        locked(tmp_path),
    ):
        pass
    with locked(tmp_path):
        pass


def test_lock_waits_then_refuses(tmp_path: Path) -> None:
    with (
        locked(tmp_path),
        pytest.raises(PluginListError, match="another plugin command is running"),
        locked(tmp_path, wait=0.15),
    ):
        pass


def test_failed_replace_keeps_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_list(tmp_path, {"a": ManagedPlugin("a", _install())})
    before = (tmp_path / "plugins.json").read_bytes()

    def fail(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        write_list(tmp_path, {"b": ManagedPlugin("b", _install())})
    assert (tmp_path / "plugins.json").read_bytes() == before
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["plugins.json"]


@pytest.mark.parametrize(
    "content", ["{not json", '{"format": 2}', "[]", '{"format": 1, "plugins": []}']
)
def test_damaged_list_names_the_path(tmp_path: Path, content: str) -> None:
    (tmp_path / "plugins.json").write_text(content)
    with pytest.raises(PluginListError, match=str(tmp_path / "plugins.json")):
        read_list(tmp_path)
    assert (tmp_path / "plugins.json").read_text() == content


@pytest.mark.parametrize("content", [b"\xff\xfe", b"[" * 100000 + b"]" * 100000])
def test_undecodable_or_too_deep_list_is_refused(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "plugins.json").write_bytes(content)
    with pytest.raises(PluginListError, match=str(tmp_path / "plugins.json")):
        read_list(tmp_path)
    assert (tmp_path / "plugins.json").read_bytes() == content


def test_malformed_record_is_refused(tmp_path: Path) -> None:
    write_list(tmp_path, {"a": ManagedPlugin("a", _install())})
    document = json.loads((tmp_path / "plugins.json").read_text())
    del document["plugins"]["a"]["current"]["lock"]
    (tmp_path / "plugins.json").write_text(json.dumps(document))
    with pytest.raises(PluginListError, match="malformed"):
        read_list(tmp_path)


@pytest.mark.parametrize(
    "folder", ["/etc", "../x", "a/../../x", "", ".", "./x", "a//b", "a/", "a/./b", "a\0b", "a\\b"]
)
def test_unsafe_folder_is_refused_on_read_and_write(tmp_path: Path, folder: str) -> None:
    with pytest.raises(PluginListError, match="install folder"):
        write_list(tmp_path, {"a": ManagedPlugin("a", _install(folder=folder))})
    assert not (tmp_path / "plugins.json").exists()

    write_list(tmp_path, {"a": ManagedPlugin("a", _install())})
    document = json.loads((tmp_path / "plugins.json").read_text())
    document["plugins"]["a"]["current"]["folder"] = folder
    (tmp_path / "plugins.json").write_text(json.dumps(document))
    with pytest.raises(PluginListError, match=str(tmp_path / "plugins.json")):
        read_list(tmp_path)
