"""A completed download imports only over a file it upgrades (integration review H1, M1).

Driven over the native API against one real host with a metadata provider, an
indexer, a download client and reviewed imports, because both findings are
about what happens on disk and in the records when the acquisition, the
reviewed import and the naming settings meet:

- a transfer grabbed before a better file arrived is refused at import, as
  upstream's import-time ``UpgradeSpecification`` refuses it, leaving the
  better file and the transfer's data untouched; a pack is judged per item;
- an upgrade named differently from the file it supersedes removes that file
  once no record names it, instead of leaving it on disk untracked.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from solarr.api.app import create_app
from solarr.events import DomainEvent, EventBus, ImportCompleted
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.acquisitions import AcquisitionStore

from .conftest import pipeline_plugins

HEADERS = {"X-Api-Key": "api-secret"}
#: 1080p Bluray is what the controlled indexer offers; the remux ranks above it.
PROFILE: dict[str, Any] = {
    "key": "wide",
    "name": "Wide",
    "groups": [["hdtv-720p"], ["bluray-1080p"], ["bluray-2160p-remux"]],
}


@dataclass(frozen=True, slots=True)
class Host:
    client: TestClient
    library: Path
    downloads: Path
    incoming: Path

    def write(self, name: str, content: bytes) -> str:
        path = self.incoming / name
        path.write_bytes(content)
        return name


@pytest.fixture
def host(tmp_path: Path) -> Iterator[Host]:
    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    downloads = tmp_path / "downloads"
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    app = create_app(
        tmp_path / "library.db", "api-secret", library_root=library, plugins=pipeline_plugins()
    )
    with TestClient(app) as client:
        for path, body in (
            ("/api/v1/quality-profiles", PROFILE),
            ("/api/v1/root-folders", {"path": str(library)}),
            (
                "/api/v1/metadata-providers",
                {
                    "key": "controlled",
                    "name": "Controlled",
                    "plugin_id": "test.controlled-metadata",
                    "configuration": dict[str, str](),
                },
            ),
            (
                "/api/v1/indexers",
                {
                    "key": "indexer",
                    "name": "Controlled indexer",
                    "plugin_id": "example.pipeline.indexer",
                    "configuration": {
                        "endpoint": "http://controlled.invalid",
                        "protocol": "torrent",
                    },
                },
            ),
            (
                "/api/v1/download-clients",
                {
                    "key": "client",
                    "name": "Client",
                    "plugin_id": "example.pipeline.client",
                    "configuration": {"directory": str(downloads)},
                },
            ),
        ):
            answered = client.post(path, headers=HEADERS, json=body)
            assert answered.status_code in (200, 201), answered.text
        yield Host(client, library, downloads, incoming)


def _add(host: Host, kind: str, namespace: str, identifier: str) -> tuple[str, list[str]]:
    added = host.client.post(
        "/api/v1/library",
        headers=HEADERS,
        json={
            "kind": kind,
            "namespace": namespace,
            "id": identifier,
            "profile": "wide",
            "root_folder": str(host.library),
        },
    )
    assert added.status_code == 201, added.text
    target = added.json()["target"]
    detail = host.client.get(f"/api/v1/library/{target}", headers=HEADERS).json()
    return target, [row["key"] for row in detail["items"]]


def _grab(host: Host, target: str, items: list[str]) -> dict[str, Any]:
    started = host.client.post(
        "/api/v1/acquisitions", headers=HEADERS, json={"target": target, "items": items}
    )
    assert started.status_code == 201, started.text
    assert started.json()["state"] == "grabbed", started.text
    return started.json()


def _grab_release(host: Host, target: str, items: list[str], title: str) -> dict[str, Any]:
    """A person's grab of a named release, which the controlled client accepts."""

    configured = host.client.put(
        "/api/v1/indexers/indexer",
        headers=HEADERS,
        json={
            "key": "indexer",
            "name": "Controlled indexer",
            "plugin_id": "example.pipeline.indexer",
            "configuration": {
                "endpoint": "http://controlled.invalid",
                "protocol": "torrent",
                "catalog": f"titles:{title}",
            },
        },
    )
    assert configured.status_code == 200, configured.text
    listed = host.client.get(
        "/api/v1/releases", headers=HEADERS, params={"target": target, "items": items}
    )
    assert listed.status_code == 200, listed.text
    chosen = next(row for row in listed.json() if row["title"] == title)
    grabbed = host.client.post(
        "/api/v1/releases/grab",
        headers=HEADERS,
        json={"candidate": chosen["id"]},
    )
    assert grabbed.status_code == 201, grabbed.text
    assert grabbed.json()["state"] == "grabbed", grabbed.text
    return grabbed.json()


def _import(host: Host, acquisition: str) -> dict[str, Any]:
    answered = host.client.post(f"/api/v1/acquisitions/{acquisition}/import", headers=HEADERS)
    assert answered.status_code == 200, answered.text
    return answered.json()


def _manual(host: Host, name: str, target: str, items: list[str]) -> dict[str, Any]:
    files = [{"path": name, "target": target, "item_keys": items}]
    body = {"folder": str(host.incoming), "files": files}
    preview = host.client.post("/api/v1/manual-import/preview", headers=HEADERS, json=body)
    assert preview.status_code == 200, preview.text
    [planned] = preview.json()
    assert planned["status"] == "ready", planned
    ran = host.client.post("/api/v1/manual-import", headers=HEADERS, json=body)
    assert ran.status_code == 200, ran.text
    [result] = ran.json()["results"]
    assert result["status"] == "imported", result
    return planned


def _files(host: Host, target: str) -> dict[str, dict[str, Any]]:
    detail = host.client.get(f"/api/v1/library/{target}", headers=HEADERS).json()
    return {row["key"]: row["file"] for row in detail["items"] if row["file"] is not None}


def _downloaded(host: Host, title: str) -> Path:
    return host.downloads / f"{title}.mkv"


def test_an_in_flight_download_does_not_replace_a_better_file_imported_meanwhile(
    host: Host,
) -> None:
    """The review's reproduction: a 1080p grab, then a 2160p remux, then completion."""

    target, items = _add(host, "movie", "tmdb", "78")
    grabbed = _grab(host, target, items)
    assert grabbed["release"]["title"] == "Blade.Runner.1982.1080p.BluRay.x264-GRP"
    remux = host.write("Blade.Runner.1982.2160p.BluRay.REMUX-GRP.mkv", b"the remux")

    planned = _manual(host, remux, target, items)

    # A person importing over a live download is told it is coming.
    assert planned["warning"] == (
        "a download for these items is still in progress; "
        "when it completes it replaces this file only if it is an upgrade"
    )
    destination = host.library / "Blade Runner (1982)" / "Blade Runner (1982).mkv"
    assert _files(host, target)[items[0]]["quality"] == "bluray-2160p-remux"

    refused = _import(host, grabbed["id"])

    assert refused["state"] == "failed"
    assert refused["message"] == (
        "not an upgrade for the existing file: existing quality "
        "Bluray-2160p Remux, new quality Bluray-1080p; release blocklisted"
    )
    # Failed, the items are free again; blocklisted, no automatic search or
    # RSS sync grabs the same release for them again.
    blocked = host.client.get("/api/v1/blocklist", headers=HEADERS).json()["items"]
    assert [(entry["release_title"], entry["reason"]) for entry in blocked] == [
        (
            grabbed["release"]["title"],
            (
                "Import failed: not an upgrade for the existing file: existing quality "
                "Bluray-2160p Remux, new quality Bluray-1080p"
            ),
        )
    ]
    assert destination.read_bytes() == b"the remux"
    present = _files(host, target)[items[0]]
    assert (present["path"], present["quality"]) == (str(destination), "bluray-2160p-remux")
    # The transfer's data is retained for a person to inspect (ADR-0040).
    assert _downloaded(host, grabbed["release"]["title"]).is_file()
    assert not list(destination.parent.glob("*.solarr-import"))


def test_a_person_s_grab_refused_at_import_fails_without_a_blocklist_entry(
    host: Host,
) -> None:
    """Only an automatic acquisition's refused release is blocklisted.

    No automatic pass repeats a person's grab, and whether to block what they
    chose is theirs to decide.
    """

    target, items = _add(host, "movie", "tmdb", "78")
    grabbed = _grab_release(host, target, items, "Blade.Runner.1982.1080p.BluRay.x264-GRP")
    _manual(
        host, host.write("Blade.Runner.1982.2160p.BluRay.REMUX-GRP.mkv", b"remux"), target, items
    )

    refused = _import(host, grabbed["id"])

    assert refused["state"] == "failed"
    assert refused["message"] == (
        "not an upgrade for the existing file: existing quality "
        "Bluray-2160p Remux, new quality Bluray-1080p"
    )
    assert host.client.get("/api/v1/blocklist", headers=HEADERS).json()["items"] == []


def test_a_person_s_grab_with_nothing_to_import_is_blocked_too(host: Host) -> None:
    """The item has no file, so the next RSS sync would grab the release again."""

    target, items = _add(host, "movie", "tmdb", "78")
    grabbed = _grab_release(host, target, items, "Blade.Runner.1982.1080p.BluRay.x264-GRP")
    downloaded = _downloaded(host, grabbed["release"]["title"])
    unknown = downloaded.rename(downloaded.with_suffix(".xyz"))
    [transfer] = host.downloads.glob("*.transfer")
    transfer.write_text(str(unknown))

    failed = _import(host, grabbed["id"])

    assert failed["state"] == "failed"
    assert failed["message"] == (
        "completed transfer contains no recognised video file; release blocklisted"
    )
    assert host.client.get("/api/v1/blocklist", headers=HEADERS).json()["total"] == 1


def test_a_normal_upgrade_still_replaces_the_file_it_improves(host: Host) -> None:
    target, items = _add(host, "movie", "tmdb", "78")
    grabbed = _grab(host, target, items)
    _manual(
        host, host.write("Blade.Runner.1982.720p.HDTV.x264-GRP.mkv", b"the hdtv"), target, items
    )
    destination = host.library / "Blade Runner (1982)" / "Blade Runner (1982).mkv"

    imported = _import(host, grabbed["id"])

    assert imported["state"] == "imported" and imported["message"] == "import complete"
    assert destination.read_bytes() == _downloaded(host, grabbed["release"]["title"]).read_bytes()
    assert _files(host, target)[items[0]]["quality"] == "bluray-1080p"


@pytest.mark.parametrize(
    ("present", "incoming", "replaced", "message"),
    [
        # Identical on every term: upstream accepts it, and so does Solarr.
        ("Blade.Runner.1982.1080p.BluRay.x264-OTHER.mkv", None, True, "import complete"),
        # A proper present is not replaced by the original release.
        (
            "Blade.Runner.1982.PROPER.1080p.BluRay.x264-OTHER.mkv",
            None,
            False,
            "not a quality revision upgrade for the existing file; release blocklisted",
        ),
        # A proper incoming replaces the original at the same quality.
        (
            "Blade.Runner.1982.1080p.BluRay.x264-OTHER.mkv",
            "Blade.Runner.1982.PROPER.1080p.BluRay.x264-GRP",
            True,
            "import complete",
        ),
        # Upstream's ``Revision.CompareTo``: a REAL beats a REPACK.
        (
            "Blade.Runner.1982.REPACK.1080p.BluRay.x264-OTHER.mkv",
            "Blade.Runner.1982.REAL.1080p.BluRay.x264-GRP",
            True,
            "import complete",
        ),
    ],
)
def test_at_equal_quality_the_revision_decides_and_an_identical_file_is_accepted(
    host: Host, present: str, incoming: str | None, replaced: bool, message: str
) -> None:
    target, items = _add(host, "movie", "tmdb", "78")
    grabbed = (
        _grab(host, target, items)
        if incoming is None
        else _grab_release(host, target, items, incoming)
    )
    _manual(host, host.write(present, b"the present file"), target, items)
    destination = host.library / "Blade Runner (1982)" / "Blade Runner (1982).mkv"

    answered = _import(host, grabbed["id"])

    assert answered["message"] == message
    assert answered["state"] == ("imported" if replaced else "failed")
    assert (destination.read_bytes() != b"the present file") is replaced
    recorded = _files(host, target)[items[0]]
    assert (recorded.get("release_title") != present) is replaced


def test_a_multi_episode_video_imports_for_the_items_it_upgrades_and_refuses_the_others(
    host: Host,
) -> None:
    target, items = _add(host, "series", "tvdb", "81189")
    e1, e2 = items
    grabbed = _grab_release(host, target, items, "Breaking.Bad.S01E01E02.1080p.BluRay.x264-GRP")
    season = host.library / "Breaking Bad (2008)" / "Season 01"
    _manual(
        host,
        host.write("Breaking.Bad.S01E01.2160p.BluRay.REMUX-GRP.mkv", b"e1 remux"),
        target,
        [e1],
    )
    _manual(
        host, host.write("Breaking.Bad.S01E02.720p.HDTV.x264-GRP.mkv", b"e2 hdtv"), target, [e2]
    )
    first = season / "Breaking Bad - S01E01.mkv"
    second = season / "Breaking Bad - S01E02.mkv"
    assert first.read_bytes() == b"e1 remux" and second.read_bytes() == b"e2 hdtv"

    imported = _import(host, grabbed["id"])

    assert imported["state"] == "imported"
    assert imported["message"] == (
        "import complete; refused for 1 of 2 items: not an upgrade for the existing file: "
        "existing quality Bluray-2160p Remux, new quality Bluray-1080p"
    )
    [placed] = imported["files"]
    recorded = _files(host, target)
    # The refused item keeps its file and its record.
    assert first.read_bytes() == b"e1 remux"
    assert (recorded[e1]["path"], recorded[e1]["quality"]) == (
        str(first),
        "bluray-2160p-remux",
    )
    # The upgraded item's record moved to the pack file; its old file is gone.
    assert (recorded[e2]["path"], recorded[e2]["quality"]) == (placed, "bluray-1080p")
    assert Path(placed).is_file() and Path(placed) != second
    assert not second.exists()


def _rename_movie_files(host: Host) -> None:
    saved = host.client.put(
        "/api/v1/naming/movie",
        headers=HEADERS,
        json={"values": {"movie_file": "{Movie Title} {Release Year}"}},
    )
    assert saved.status_code == 200, saved.text


def test_an_upgrade_after_a_naming_change_removes_the_file_it_superseded(host: Host) -> None:
    """The review's reproduction: import, save a new file template, upgrade."""

    target, items = _add(host, "movie", "tmdb", "78")
    first = _import(host, _grab(host, target, items)["id"])
    old = Path(first["files"][0])
    assert old == host.library / "Blade Runner (1982)" / "Blade Runner (1982).mkv"
    _rename_movie_files(host)
    upgrade = _grab_release(host, target, items, "Blade.Runner.1982.2160p.BluRay.REMUX-GRP")

    imported = _import(host, upgrade["id"])

    new = host.library / "Blade Runner (1982)" / "Blade Runner 1982.mkv"
    assert imported["state"] == "imported" and imported["message"] == "import complete"
    assert imported["files"] == [str(new)]
    assert new.is_file()
    assert not old.exists()
    assert _files(host, target)[items[0]]["path"] == str(new)
    assert sorted(path.name for path in old.parent.iterdir()) == ["Blade Runner 1982.mkv"]


def test_a_file_another_item_still_records_is_kept(host: Host) -> None:
    target, items = _add(host, "series", "tvdb", "81189")
    e1, e2 = items
    _manual(
        host, host.write("Breaking.Bad.S01E01E02.720p.HDTV.x264-GRP.mkv", b"both"), target, items
    )
    shared = Path(_files(host, target)[e1]["path"])
    assert _files(host, target)[e2]["path"] == str(shared)

    imported = _import(host, _grab(host, target, [e2])["id"])

    assert imported["state"] == "imported" and imported["message"] == "import complete"
    recorded = _files(host, target)
    assert recorded[e2]["path"] == imported["files"][0] != str(shared)
    # The first episode still records the multi-episode file, so it stays.
    assert shared.read_bytes() == b"both"
    assert recorded[e1]["path"] == str(shared)


def test_a_superseded_file_that_cannot_be_removed_is_reported_and_the_import_stands(
    host: Host,
) -> None:
    target, items = _add(host, "movie", "tmdb", "78")
    first = _import(host, _grab(host, target, items)["id"])
    old = Path(first["files"][0])
    # A link swapped in for the recorded file is never followed or unlinked.
    elsewhere = host.incoming / "elsewhere.mkv"
    os.replace(old, elsewhere)
    old.symlink_to(elsewhere)
    _rename_movie_files(host)
    upgrade = _grab_release(host, target, items, "Blade.Runner.1982.2160p.BluRay.REMUX-GRP")

    imported = _import(host, upgrade["id"])

    new = host.library / "Blade Runner (1982)" / "Blade Runner 1982.mkv"
    assert imported["state"] == "imported"
    assert imported["message"] == (
        f"import complete; superseded file {old} was not removed: "
        f"refusing symlinked managed file path: {str(old)!r}"
    )
    assert _files(host, target)[items[0]]["path"] == str(new)
    assert old.is_symlink() and elsewhere.is_file()


def test_the_warning_is_absent_without_a_live_download(host: Host) -> None:
    target, items = _add(host, "movie", "tmdb", "78")
    name = host.write("Blade.Runner.1982.720p.HDTV.x264-GRP.mkv", b"the hdtv")
    scanned = host.client.get(
        "/api/v1/manual-import", headers=HEADERS, params={"folder": str(host.incoming)}
    ).json()
    [file] = scanned["files"]
    assert cast(dict[str, Any], file["proposal"])["warning"] == ""
    assert _manual(host, name, target, items)["warning"] == ""


def test_a_superseded_name_that_is_the_placed_file_is_not_unlinked(host: Host) -> None:
    """An aliasing mount can spell the new file under the old name; it must survive.

    A case-insensitive share makes a case-only template change such an alias.
    The test reproduces the same directory-entry identity with a hard link to
    the transfer, which the import links into place.
    """

    target, items = _add(host, "movie", "tmdb", "78")
    old = Path(_import(host, _grab(host, target, items)["id"])["files"][0])
    _rename_movie_files(host)
    upgrade = _grab_release(host, target, items, "Blade.Runner.1982.2160p.BluRay.REMUX-GRP")
    old.unlink()
    old.hardlink_to(_downloaded(host, upgrade["release"]["title"]))

    imported = _import(host, upgrade["id"])

    new = Path(imported["files"][0])
    assert imported["state"] == "imported" and imported["message"] == "import complete"
    assert new != old and new.samefile(old)
    assert _files(host, target)[items[0]]["path"] == str(new)


def test_an_import_whose_acquisition_update_is_refused_is_announced_and_cleans_up_on_retry(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file records and the acquisition update are one write.

    A lock timeout on the update used to keep the file records, so the retry
    took the import as done: no ImportCompleted, the superseded file left on
    disk untracked.
    """

    target, items = _add(host, "movie", "tmdb", "78")
    first = _import(host, _grab(host, target, items)["id"])
    old = Path(first["files"][0])
    _rename_movie_files(host)
    upgrade = _grab_release(host, target, items, "Blade.Runner.1982.2160p.BluRay.REMUX-GRP")
    announced: list[ImportCompleted] = []
    deliver = EventBus._deliver

    def capture(bus: EventBus, event: DomainEvent) -> None:
        if isinstance(event, ImportCompleted):
            announced.append(event)
        deliver(bus, event)

    monkeypatch.setattr(EventBus, "_deliver", capture)
    update = AcquisitionStore.update
    refusals: list[str] = []

    def refuse_once(store: AcquisitionStore, record: AcquisitionRecord) -> AcquisitionRecord:
        if record.state is AcquisitionState.IMPORTED and not refusals:
            refusals.append(record.id)
            raise OperationalError("UPDATE acquisitions", {}, Exception("database is locked"))
        return update(store, record)

    monkeypatch.setattr(AcquisitionStore, "update", refuse_once)

    with pytest.raises(OperationalError):
        _import(host, upgrade["id"])

    # Nothing of the refused write stands: the old file is still the record.
    assert refusals == [upgrade["id"]]
    assert _files(host, target)[items[0]]["path"] == str(old)
    assert announced == []

    imported = _import(host, upgrade["id"])

    new = host.library / "Blade Runner (1982)" / "Blade Runner 1982.mkv"
    assert imported["state"] == "imported" and imported["message"] == "import complete"
    assert _files(host, target)[items[0]]["path"] == str(new)
    assert [(event.record.id, event.is_upgrade) for event in announced] == [(upgrade["id"], True)]
    assert not old.exists()
