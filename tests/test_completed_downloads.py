"""Opt-in removal of imported transfers their client is finished with (ADR-0071 Decision 5).

Driven through a whole host: the setting is saved through its route, and each
monitor pass is the host's own, over the pipeline client's real transfers.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from solarr.plugins.channel import ScriptedCall
from solarr.queue import AcquisitionState
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus

from .test_blocklist import HEADERS, _add, _runtime, _scripts, _search
from .test_blocklist import client as client  # noqa: PLC0414 -- re-exported fixture

_ROUTE = "/api/v1/settings/completed-downloads"


def _imported(client: TestClient, tmp_path: Path) -> tuple[str, str, Path]:
    target, items = _add(client, "movie", "tmdb", "78")
    grabbed = _search(client, target, items)
    imported = _runtime(client).imports.import_completed(grabbed["id"])
    assert imported.state is AcquisitionState.IMPORTED, imported.message
    assert imported.handle is not None
    return grabbed["id"], imported.handle, next((tmp_path / "downloads").glob("*.mkv"))


def _remove_finished(client: TestClient, remove: bool = True) -> None:
    saved = client.put(_ROUTE, headers=HEADERS, json={"remove": remove})
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"remove": remove}


def _pass(client: TestClient) -> None:
    _runtime(client).acquisition_monitor.reconcile()


def test_the_setting_is_off_until_saved_and_needs_settings_permission(
    client: TestClient,
) -> None:
    assert client.get(_ROUTE, headers=HEADERS).json() == {"remove": False}
    assert client.put(_ROUTE, json={"remove": True}).status_code == 401

    _remove_finished(client)

    assert client.get(_ROUTE, headers=HEADERS).json() == {"remove": True}


def test_while_off_a_finished_imported_transfer_stays_in_its_client(
    client: TestClient, tmp_path: Path
) -> None:
    _acquisition, _handle, payload = _imported(client, tmp_path)

    _pass(client)

    assert payload.is_file()


def test_a_finished_imported_transfer_is_removed_with_its_data_and_the_entry_says_so(
    client: TestClient, tmp_path: Path
) -> None:
    acquisition, handle, payload = _imported(client, tmp_path)
    library_file = Path(_runtime(client).acquisitions.get(acquisition).files[0])
    _remove_finished(client)

    _pass(client)

    assert not payload.exists()
    assert not (tmp_path / "downloads" / f"{handle}.transfer").exists()
    assert library_file.is_file()
    entry = _runtime(client).acquisitions.get(acquisition)
    # Still imported, no longer bound to a transfer the client has forgotten.
    assert (entry.state, entry.handle) == (AcquisitionState.IMPORTED, None)
    assert _runtime(client).acquisitions.history(acquisition)[-1].message == (
        "removed from the download client with its data"
    )


def test_a_transfer_still_seeding_is_left_until_its_client_is_done(
    client: TestClient, tmp_path: Path
) -> None:
    _acquisition, handle, payload = _imported(client, tmp_path)
    seeding = tmp_path / "downloads" / f"{handle}.seeding"
    seeding.touch()
    _remove_finished(client)

    _pass(client)
    assert payload.is_file()

    seeding.unlink()
    _pass(client)
    assert not payload.exists()


def test_a_transfer_no_imported_entry_is_bound_to_is_never_removed(
    client: TestClient, tmp_path: Path
) -> None:
    target, items = _add(client, "movie", "tmdb", "78")
    _search(client, target, items)
    payload = next((tmp_path / "downloads").glob("*.mkv"))
    _remove_finished(client)
    # Still grabbed: finished in the client, waiting to import.
    _scripts(client)[("*", "status")] = _downloading

    _pass(client)

    assert payload.is_file()


def _downloading(call: ScriptedCall) -> DownloadStatus:
    return DownloadStatus(
        cast(DownloadHandle, call.arguments[0]), DownloadState.DOWNLOADING, "downloading"
    )


@pytest.mark.parametrize("answer", ["unscoped", "failing"])
def test_a_client_that_cannot_list_its_own_is_skipped_and_said_once(
    client: TestClient,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    answer: str,
) -> None:
    _acquisition, _handle, payload = _imported(client, tmp_path)
    _remove_finished(client)

    def listing(_call: ScriptedCall) -> object:
        if answer == "failing":
            raise ConnectionError("client unreachable")
        return None

    _scripts(client)[("*", "transfers")] = listing
    with caplog.at_level(logging.WARNING, logger="solarr.acquisition.completed_downloads"):
        _pass(client)
        _pass(client)

    assert payload.is_file()
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert "client" in warnings[0].getMessage()

    del _scripts(client)[("*", "transfers")]
    _pass(client)
    assert not payload.exists()


def test_a_guard_that_holds_pass_after_pass_is_said_once(
    client: TestClient, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    acquisition, handle, _payload = _imported(client, tmp_path)
    library_file = Path(_runtime(client).acquisitions.get(acquisition).files[0])
    # The client reports the library's own file as the transfer's.
    (tmp_path / "downloads" / f"{handle}.transfer").write_text(str(library_file))
    _remove_finished(client)

    with caplog.at_level(logging.WARNING, logger="solarr.acquisition.completed_downloads"):
        _pass(client)
        _pass(client)

    assert library_file.is_file()
    refusals = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert refusals == [
        (
            f"finished download {handle} on client client was not removed: "
            f"left in the download client: its file {library_file} is a library file"
        )
    ]
