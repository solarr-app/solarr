"""Importing an audiobook a person already has (ADR-0047, ADR-0091).

Every scenario drives the native API over real files and asserts the disk and
the records: sources survive, nothing is overwritten, a book of several files
is never imported in part and a repeated request converges.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
from collections.abc import Iterator, Mapping, Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import solarr.imports.manual
from solarr.files import publication as import_publication
from solarr.files.records import ItemFile, ItemFilePart
from solarr.imports.manual import ImportRequest, ManualImportService
from solarr.imports.unit import UnitImports
from solarr.media import AudiobookModule, LibraryTarget
from solarr.media.info import AudioTrack, FfprobeReader, MediaFacts, UnreadableVideo
from solarr.quality.definitions import DEFAULT_AUDIOBOOK_PROFILE
from solarr.routes.kernel import Runtime
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolder
from solarr_parser import Revision
from solarr_plugin_api import MetadataCredit, MetadataIdentifier, MetadataKind, MetadataResult

from .conftest import enable_audiobooks
from .test_import_journal import Crash
from .test_manual_import import HEADERS, Host, _item_files, _movie, _preview, _run, _scan
from .test_manual_journal import _stop_at

ASIN = "B002V1OF70"


class Book:
    def __init__(self, host: Host, client: TestClient) -> None:
        self.host = host
        self.client = client
        runtime = self.runtime
        runtime.root_folders.add(RootFolder(None, str(host.library)))
        self.folder = host.library / "Frank Herbert" / "Dune"
        added = runtime.library_writes.add_audiobook(
            MetadataResult(
                MetadataKind.AUDIOBOOK,
                "Dune",
                (MetadataIdentifier("audible", f"com:{ASIN}"),),
                credits=(MetadataCredit("author", "Frank Herbert"),),
            ),
            owner="audiobook",
            provider_instance_key="audible",
            refreshed=datetime(2026, 1, 1, tzinfo=UTC),
            root_folder_key=str(host.library),
            profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
            path=str(self.folder),
        )
        self.target = added.target
        self.name = f"audiobook/{added.target.key}"

    @property
    def runtime(self) -> Runtime:
        return cast(Runtime, cast(FastAPI, self.client.app).state.runtime)

    @property
    def service(self) -> ManualImportService:
        return self.runtime.manual_imports

    def chapters(self, count: int = 40, folder: str = "Dune") -> list[str]:
        paths = [f"{folder}/{number:02} - Dune.mp3" for number in range(1, count + 1)]
        for number, path in enumerate(paths, 1):
            self.host.write(path, f"chapter {number}".encode())
        return paths

    def chosen(self, path: str, paths: list[str] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"path": path, "target": self.name, "item_keys": ["default"]}
        if paths is not None:
            body["paths"] = paths
        return body

    def request(self, path: str, paths: tuple[str, ...] = ()) -> ImportRequest:
        return ImportRequest(path, self.target, ("default",), paths)

    def destinations(self, count: int = 40) -> list[Path]:
        return [self.folder / f"{number:02} - Dune.mp3" for number in range(1, count + 1)]

    def recorded(self) -> list[ItemFile]:
        return [one for one in self.runtime.item_files.list() if one.target == self.target]


@pytest.fixture
def host(tmp_path: Path) -> Host:
    host = Host(tmp_path)
    enable_audiobooks(host.database)
    return host


@pytest.fixture
def book(host: Host) -> Iterator[Book]:
    with host.start() as client:
        yield Book(host, client)


def _probe(
    book: Book, monkeypatch: pytest.MonkeyPatch, tags: Mapping[str, tuple[tuple[str, str], ...]]
) -> list[Path]:
    """Stand in for ffprobe: each file states the tags given for its name."""

    read: list[Path] = []

    def reading(path: Path, *, timeout: float | None = None) -> MediaFacts:
        read.append(path)
        stated = tags.get(path.name, ())
        return MediaFacts("mp3", 60.0, None, (AudioTrack("mp3", bitrate=64_000),), tags=stated)

    monkeypatch.setattr(book.service, "_read_source", reading)
    return read


def test_a_folder_of_chapters_is_one_unit_and_scanning_reads_no_file(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = book.chapters()
    host.write("Dune/cover.jpg", b"art")
    host.write("Dune/metadata.json", b"{}")
    read = _probe(book, monkeypatch, {})
    real_open = os.open
    opened: list[str] = []

    def watching(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if str(path).endswith(".mp3"):
            opened.append(str(path))
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", watching)
    scan = _scan(book.client, host.source)

    assert (read, opened) == ([], [])
    [unit] = scan["files"]
    assert unit["path"] == paths[0]
    assert unit["match"] == "matched"
    assert unit["reason"] == ""
    assert unit["size"] == sum(len(f"chapter {number}") for number in range(1, 41))
    assert [part["path"] for part in unit["parts"]] == paths
    assert [part["position"] for part in unit["parts"]] == list(range(1, 41))
    proposal = unit["proposal"]
    assert proposal["status"] == "ready"
    assert proposal["destinations"] == [str(path) for path in book.destinations()]
    assert proposal["destination"] == proposal["destinations"][0]


def test_films_and_books_in_one_folder_are_each_read_as_their_own(host: Host, book: Book) -> None:
    movie = _movie("heat", "Heat", 1995)
    assert book.client.post("/api/v1/movies", headers=HEADERS, json=movie).status_code == 200
    host.write("Heat.1995.mkv", b"film")
    host.write("Heat.1995.mp3", b"not the film")
    book.chapters(2)

    files = {file["path"]: file for file in _scan(book.client, host.source)["files"]}

    assert files["Heat.1995.mkv"]["candidates"][0]["target"] == "movie/heat"
    assert files["Heat.1995.mkv"]["parts"] == []
    assert files["Heat.1995.mkv"]["proposal"]["destinations"] == []
    assert files["Heat.1995.mp3"]["candidates"] == []
    assert files["Dune/01 - Dune.mp3"]["candidates"][0]["target"] == book.name


def test_a_chapter_named_like_another_book_stays_with_its_folder(host: Host, book: Book) -> None:
    for name in ("01 - Dune Messiah.mp3", "02 - Arrakis.mp3"):
        host.write(f"Dune/{name}", b"x")

    [unit] = _scan(book.client, host.source)["files"]

    assert [candidate["target"] for candidate in unit["candidates"]] == [book.name]


def _blocked(book: Book, paths: list[str]) -> str:
    [unit] = _scan(book.client, book.host.source)["files"]
    [preview] = _preview(book.client, book.host.source, [book.chosen(paths[0])])
    [result] = _run(book.client, book.host.source, [book.chosen(paths[0])])["results"]
    assert (unit["proposal"]["status"], preview["status"], result["status"]) == (
        "blocked",
        "blocked",
        "failed",
    )
    assert unit["reason"] == preview["reason"] == result["message"]
    assert not book.folder.exists()
    assert book.recorded() == []
    return preview["reason"]


def test_a_folder_that_cannot_be_read_blocks_the_book(host: Host, book: Book) -> None:
    paths = book.chapters(2, "Dune/CD1")
    locked = host.write("Dune/CD2/01.mp3", b"x").parent
    locked.chmod(0)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("permissions are not enforced")
        assert "cannot be read" in _blocked(book, paths)
    finally:
        locked.chmod(0o755)


def test_a_linked_chapter_blocks_the_book(host: Host, book: Book, tmp_path: Path) -> None:
    paths = book.chapters(2)
    elsewhere = tmp_path / "elsewhere.mp3"
    elsewhere.write_bytes(b"x")
    (host.source / "Dune" / "03 - Dune.mp3").symlink_to(elsewhere)

    assert "symbolic link" in _blocked(book, paths)


def test_a_name_that_cannot_be_read_blocks_the_book(host: Host, book: Book) -> None:
    paths = book.chapters(2)
    try:
        (host.source / "Dune" / os.fsdecode(b"03 - \xff.mp3")).write_bytes(b"x")
    except OSError:
        pytest.skip("the filesystem takes only UTF-8 names")

    assert "name that cannot be read" in _blocked(book, paths)


def test_folders_too_deep_block_the_book(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = book.chapters(2)
    host.write("Dune/CD2/03 - Dune.mp3", b"x")
    monkeypatch.setattr(solarr.imports.manual, "MAX_DEPTH", 1)

    assert "too deep" in _blocked(book, paths)


def test_a_scan_that_stopped_at_its_cap_blocks_the_book(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = book.chapters(5)
    monkeypatch.setattr(solarr.imports.manual, "MAX_FILES", 3)

    assert "stopped at 3 files" in _blocked(book, paths)
    [preview] = _preview(book.client, host.source, [book.chosen(paths[0], paths[:2])])
    assert "stopped at 3 files" in preview["reason"]


def test_one_chapter_is_never_imported_as_the_book(host: Host, book: Book) -> None:
    paths = book.chapters(3)

    for chosen in (book.chosen(paths[1]), book.chosen(paths[1], [paths[1]])):
        [preview] = _preview(book.client, host.source, [chosen])
        [result] = _run(book.client, host.source, [chosen])["results"]
        assert (preview["status"], result["status"]) == ("blocked", "failed")
        assert "several files" in preview["reason"]
    # The path the scan answered stands for all of them.
    [preview] = _preview(book.client, host.source, [book.chosen(paths[0])])
    assert len(preview["destinations"]) == 3
    assert book.recorded() == []


def test_a_group_beside_another_file_is_imported_only_as_a_person_names_it(
    host: Host, book: Book
) -> None:
    paths = ["01 - The Desert.mp3", "02 - The Spice.mp3"]
    for path in [*paths, "Emma.mp3"]:
        host.write(path, path.encode())

    unit = _scan(book.client, host.source)["files"][0]
    assert (unit["proposal"], unit["match"]) == (None, "unmatched")
    assert "name" in unit["reason"]
    [refused] = _run(book.client, host.source, [book.chosen(paths[0])])["results"]
    assert refused["status"] == "failed"
    [preview] = _preview(book.client, host.source, [book.chosen(paths[1], paths[::-1])])
    assert preview["status"] == "ready"
    [result] = _run(book.client, host.source, [book.chosen(paths[0], paths)])["results"]

    assert result["status"] == "imported"
    assert [path.read_bytes() for path in book.destinations(2)] == [p.encode() for p in paths]


@pytest.mark.parametrize("name", ["02 - The Spice.mp3", "Emma.mp3"])
def test_one_path_in_paths_is_a_persons_choice_of_an_unsure_unit(
    host: Host, book: Book, name: str
) -> None:
    for one in ["01 - The Desert.mp3", "02 - The Spice.mp3", "Emma.mp3"]:
        host.write(one, one.encode())

    [result] = _run(book.client, host.source, [book.chosen(name, [name])])["results"]

    assert result["status"] == "imported", result["message"]
    assert Path(result["destination"]).read_bytes() == name.encode()
    assert result["destinations"] == []


def test_the_order_a_person_gives_is_kept_unless_tags_order_every_file(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = book.chapters(3)
    given = [paths[2], paths[0], paths[1]]
    _probe(book, monkeypatch, {"01 - Dune.mp3": (("track", "1"),)})

    [result] = _run(book.client, host.source, [book.chosen(paths[0], given)])["results"]

    assert result["status"] == "imported", result["message"]
    assert [path.read_bytes() for path in book.destinations(3)] == [
        b"chapter 3",
        b"chapter 1",
        b"chapter 2",
    ]


@pytest.mark.parametrize(
    "files",
    [
        [("Dune/01 - Dune.mp3", None), ("Dune/01 - Dune.mp3", None)],
        [("Dune/01 - Dune.mp3", None), ("./Dune//01 - Dune.mp3", None)],
        [("Dune/01 - Dune.mp3", ["Dune/01 - Dune.mp3", "Dune/./01 - Dune.mp3"])],
        [
            ("Dune/01 - Dune.mp3", None),
            ("Dune/02 - Dune.mp3", ["Dune/02 - Dune.mp3", "Dune/03 - Dune.mp3"]),
        ],
    ],
)
def test_one_file_named_twice_is_refused_whole(
    host: Host, book: Book, files: list[tuple[str, list[str] | None]]
) -> None:
    book.chapters(3)
    body = {"folder": str(host.source), "files": [book.chosen(*one) for one in files]}

    for route in ("/api/v1/manual-import", "/api/v1/manual-import/preview"):
        response = book.client.post(route, headers=HEADERS, json=body)
        assert response.status_code == 422, response.text
    assert not book.folder.exists()


def test_a_path_outside_its_paths_and_two_videos_are_refused(host: Host, book: Book) -> None:
    paths = book.chapters(3)
    [preview] = _preview(book.client, host.source, [book.chosen(paths[0], paths[1:])])
    assert preview["reason"] == "path must be one of paths"
    movie = _movie("heat", "Heat", 1995)
    assert book.client.post("/api/v1/movies", headers=HEADERS, json=movie).status_code == 200
    films = ["a.mkv", "b.mkv"]
    for name in films:
        host.write(name, b"film")
    chosen = {"path": "a.mkv", "paths": films, "target": "movie/heat", "item_keys": ["default"]}

    [preview] = _preview(book.client, host.source, [chosen])

    assert preview["reason"] == "this title takes one file at a time"


def test_tags_order_the_chapters_and_state_the_quality(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = book.chapters(3)
    tags = {f"{n:02} - Dune.mp3": (("track", str(4 - n)),) for n in (1, 2, 3)}
    _probe(book, monkeypatch, tags)

    [preview] = _preview(book.client, host.source, [book.chosen(paths[0])])
    [result] = _run(book.client, host.source, [book.chosen(paths[0])])["results"]

    assert preview["quality"] == "mp3-low"
    assert result["status"] == "imported", result["message"]
    assert [path.read_bytes() for path in book.destinations(3)] == [
        b"chapter 3",
        b"chapter 2",
        b"chapter 1",
    ]


@pytest.mark.parametrize(
    ("facts", "said"),
    [
        (
            MediaFacts("mp3", 1, None, (AudioTrack("mp3"),), tags=(("asin", "B000000001"),)),
            "another recording",
        ),
        (MediaFacts("mp3", 1, None, ()), "no audio stream"),
        (UnreadableVideo("nothing"), "no media"),
    ],
)
def test_a_chapter_that_must_not_be_imported_refuses_the_book(
    host: Host,
    book: Book,
    monkeypatch: pytest.MonkeyPatch,
    facts: MediaFacts | Exception,
    said: str,
) -> None:
    paths = book.chapters(3)

    def reading(path: Path, *, timeout: float | None = None) -> MediaFacts | None:
        if not path.name.startswith("02"):
            return None
        if isinstance(facts, Exception):
            raise facts
        return facts

    monkeypatch.setattr(book.service, "_read_source", reading)
    [preview] = _preview(book.client, host.source, [book.chosen(paths[0])])
    [result] = _run(book.client, host.source, [book.chosen(paths[0])])["results"]

    assert (preview["status"], result["status"]) == ("blocked", "failed")
    assert preview["reason"] == result["message"]
    assert preview["reason"].startswith("02 - Dune.mp3: ")
    assert said in preview["reason"]
    assert not book.folder.exists()


def test_a_spent_probe_budget_leaves_the_names_order(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = book.chapters(3)
    read = _probe(book, monkeypatch, {})
    monkeypatch.setattr(solarr.imports.manual, "SOURCE_READ_BUDGET", 0.0)

    [result] = _run(book.client, host.source, [book.chosen(paths[0])])["results"]

    assert result["status"] == "imported"
    assert read == []
    assert book.destinations(3)[0].read_bytes() == b"chapter 1"


def test_a_book_of_one_file_is_imported_without_ffprobe(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    host.write("Dune.m4b", b"the whole book")
    journal = book.runtime.manual_imports._imports.units
    monkeypatch.setattr(journal, "publish_manual", None)

    [unit] = _scan(book.client, host.source)["files"]
    assert (unit["match"], unit["parts"]) == ("matched", [])
    request = [book.chosen("Dune.m4b")]
    [result] = _run(book.client, host.source, request)["results"]

    assert result["status"] == "imported", result["message"]
    assert Path(result["destination"]) == book.folder / "Dune.m4b"
    assert result["destinations"] == []
    [recorded] = book.recorded()
    assert (recorded.quality, recorded.release_title) == ("m4b-standard", "Dune.m4b")
    assert _run(book.client, host.source, request)["already_imported"] == 1


def test_a_book_added_before_the_folder_held_its_asin_stays_where_it_is(
    host: Host, book: Book
) -> None:
    """A new default names only the folders of books added after it (ADR-0050)."""

    assert ASIN in book.runtime.naming.config("audiobook").examples[0].path
    host.write("Dune.m4b", b"the whole book")

    [result] = _run(book.client, host.source, [book.chosen("Dune.m4b")])["results"]
    response = book.client.post(
        "/api/v1/file-organization/preview",
        headers=HEADERS,
        json={"target": {"owner": book.target.owner, "key": book.target.key}},
    )

    placed = str(book.folder / "Dune.m4b")
    assert (result["status"], result["destination"]) == ("imported", placed)
    assert response.status_code < 300, response.text
    assert [
        (entry["status"], entry["source"], entry["destination"])
        for entry in response.json()["entries"]
    ] == [("unchanged", placed, placed)]


def test_forty_chapters_are_imported_beside_what_is_already_there_and_once(
    host: Host, book: Book
) -> None:
    paths = book.chapters()
    book.folder.mkdir(parents=True)
    (book.folder / "cover.jpg").write_bytes(b"art")
    (book.folder / "metadata.json").write_bytes(b"{}")
    request = [book.chosen(paths[0])]

    outcome = _run(book.client, host.source, request)

    assert outcome["imported"] == 1, outcome
    [result] = outcome["results"]
    assert result["destinations"] == [str(path) for path in book.destinations()]
    [recorded] = book.recorded()
    assert recorded.parts == tuple(
        ItemFilePart(str(path), "primary", len(f"chapter {number}"), number)
        for number, path in enumerate(book.destinations(), 1)
    )
    assert recorded.release_title == "Dune"
    assert (book.folder / "cover.jpg").read_bytes() == b"art"
    assert (book.folder / "metadata.json").read_bytes() == b"{}"
    assert sorted(path.name for path in book.folder.iterdir()) == sorted(
        ["cover.jpg", "metadata.json", *(path.name for path in book.destinations())]
    )
    assert all((host.source / path).exists() for path in paths)
    again = _run(book.client, host.source, request)
    assert again["already_imported"] == 1, again
    [unit] = _scan(book.client, host.source)["files"]
    assert unit["proposal"]["status"] == "already_imported"
    assert len(_item_files(book.client)) == 1


def test_chapters_already_in_the_books_folder_are_adopted(host: Host, book: Book) -> None:
    book.folder.mkdir(parents=True)
    for number, path in enumerate(book.destinations(2), 1):
        path.write_bytes(f"chapter {number}".encode())

    [unit] = _scan(book.client, book.folder)["files"]
    [result] = _run(book.client, book.folder, [book.chosen(unit["path"])])["results"]

    assert result["status"] == "imported", result["message"]
    assert [path.read_bytes() for path in book.destinations(2)] == [b"chapter 1", b"chapter 2"]
    assert sorted(book.folder.iterdir()) == book.destinations(2)


def test_a_file_at_a_chapters_name_is_never_overwritten(host: Host, book: Book) -> None:
    paths = book.chapters(3)
    book.folder.mkdir(parents=True)
    book.destinations(3)[1].write_bytes(b"somebody else's")

    [preview] = _preview(book.client, host.source, [book.chosen(paths[0])])
    [result] = _run(book.client, host.source, [book.chosen(paths[0])])["results"]

    assert result["status"] == "failed"
    assert "refusing to overwrite" in result["message"]
    assert preview["reason"] == result["message"]
    assert sorted(book.folder.iterdir()) == [book.destinations(3)[1]]


def test_files_the_item_already_has_are_never_removed_by_an_import(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The items' files appear after the plan: only the publication's check is left."""

    paths = book.chapters(3)
    book.folder.mkdir(parents=True)
    held = book.folder / "Dune.m4b"
    units = book.service._imports.units
    real = UnitImports.publish_manual

    def meanwhile(*args: Any) -> Any:
        held.write_bytes(b"the copy already owned")
        book.runtime.item_files.record(
            ItemFile(
                None,
                book.target,
                "default",
                str(held),
                "m4b-high",
                Revision(),
                22,
                0,
                "Dune",
                None,
                datetime.now(UTC),
            )
        )
        return real(units, *args)

    monkeypatch.setattr(units, "publish_manual", meanwhile)

    [result] = _run(book.client, host.source, [book.chosen(paths[0])])["results"]

    assert result["status"] == "failed"
    assert "already has a file" in result["message"]
    assert held.read_bytes() == b"the copy already owned"
    assert [one.path for one in book.recorded()] == [str(held)]
    assert not any(path.exists() for path in book.destinations(3))


def _crashed(book: Book, paths: list[str], crash: Any) -> None:
    with crash, pytest.raises(Crash):
        book.service.run(str(book.host.source), [book.request(paths[0])])


def _phases(book: Book) -> list[str]:
    with closing(sqlite3.connect(book.host.database)) as connection:
        return [row[0] for row in connection.execute("SELECT phase FROM import_unit_journals")]


@pytest.mark.parametrize(
    ("boundary", "status"),
    [
        (("_stage", 17, import_publication), "imported"),
        (("_publish", 18, import_publication), "already_imported"),
        (("_commit", 1, UnitImports), "already_imported"),
    ],
)
def test_repeating_an_interrupted_import_finishes_it(
    book: Book, boundary: tuple[str, int, object], status: str
) -> None:
    paths = book.chapters()
    _crashed(book, paths, _stop_at(*boundary))

    [result] = book.service.run(str(book.host.source), [book.request(paths[0])])

    assert (result.status, _phases(book)) == (status, ["done"]), result.message
    assert [path.read_bytes() for path in book.destinations()] == [
        f"chapter {number}".encode() for number in range(1, 41)
    ]
    assert len(book.recorded()) == 1
    assert [p for p in book.folder.iterdir() if p not in book.destinations()] == []


def test_a_restart_finishes_an_import_interrupted_while_publishing(host: Host) -> None:
    with host.start() as client:
        book = Book(host, client)
        paths = book.chapters()
        _crashed(book, paths, _stop_at("_publish", 18))
        assert book.recorded() == []

    with host.start() as client:
        runtime = cast(Runtime, cast(FastAPI, client.app).state.runtime)
        [recorded] = runtime.item_files.list()
        assert len(recorded.parts) == 40
        assert all(Path(part.path).exists() for part in recorded.parts)


def test_a_foreign_file_leaves_the_import_waiting_and_visible(
    book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = book.chapters()
    foreign = book.destinations()[16]
    real = import_publication._publish
    raced: list[Path] = []

    def racing(root: Path, staged: Path, destination: Path, **kwargs: Any) -> bool:
        if destination == foreign and not raced:
            raced.append(destination)
            foreign.write_bytes(b"somebody else's")
        return real(root, staged, destination, **kwargs)

    monkeypatch.setattr(import_publication, "_publish", racing)
    request = [book.chosen(paths[0])]

    [result] = _run(book.client, book.host.source, request)["results"]

    assert result["status"] == "failed"
    assert "needs a person" in result["message"]
    assert foreign.read_bytes() == b"somebody else's"
    assert book.recorded() == []
    said = _imports_check(book.client)
    assert said == "Unfinished manual imports (repeat one to finish it or see why): Dune"
    # Organizing waits too.
    response = book.client.post(
        "/api/v1/file-organization/preview",
        headers=HEADERS,
        json={"target": {"owner": book.target.owner, "key": book.target.key}},
    )
    assert response.status_code == 409, response.text
    # A repeat says the same while it is there.
    [again] = _run(book.client, book.host.source, request)["results"]
    assert "unfinished" in again["message"]
    foreign.unlink()
    [done] = _run(book.client, book.host.source, request)["results"]
    assert done["status"] == "already_imported", done["message"]
    assert len(book.recorded()) == 1
    assert "Dune" not in _imports_check(book.client)


def _imports_check(client: TestClient) -> str:
    response = client.get("/api/v1/diagnostics/health", headers=HEADERS)
    assert response.status_code == 200, response.text
    return next(one["message"] for one in response.json()["checks"] if one["id"] == "host:imports")


def test_an_unfinished_import_can_be_given_up_with_the_title(book: Book) -> None:
    paths = book.chapters()
    _crashed(book, paths, _stop_at("_publish", 18))

    response = book.client.delete(
        f"/api/v1/library/{book.name}", headers=HEADERS, params={"delete_files": False}
    )

    assert response.status_code < 300, response.text
    assert _phases(book) == []


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="no ffmpeg"
)
def test_real_chapters_are_ordered_and_graded_from_what_ffprobe_reads(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    ffprobe = shutil.which("ffprobe")
    assert ffprobe is not None
    monkeypatch.setattr(book.service, "_read_source", FfprobeReader(ffprobe).read)
    (host.source / "Dune").mkdir()
    for name, track in (("01.mp3", 2), ("02.mp3", 1)):
        subprocess.run(
            [
                "ffmpeg", "-nostdin", "-loglevel", "error",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "0.2",
                "-b:a", "128k", "-metadata", f"track={track}",
                "-metadata", f"ASIN={ASIN}", str(host.source / "Dune" / name),
            ],
            check=True,
        )  # fmt: skip

    [preview] = _preview(book.client, host.source, [book.chosen("Dune/01.mp3")])
    [result] = _run(book.client, host.source, [book.chosen("Dune/01.mp3")])["results"]

    assert (preview["quality"], result["status"]) == ("mp3-standard", "imported"), result
    assert [path.read_bytes() for path in book.destinations(2)] == [
        (host.source / "Dune" / name).read_bytes() for name in ("02.mp3", "01.mp3")
    ]


# -- what a scan lists -------------------------------------------------------


def _listed(client: TestClient, folder: Path) -> dict[str, dict[str, Any]]:
    return {file["path"]: file for file in _scan(client, folder)["files"]}


def test_scanning_and_checking_many_books_groups_the_folder_once(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [f"Dune {number}/Dune.m4b" for number in range(5)]
    for path in paths:
        host.write(path, b"x")
    grouped: list[int] = []
    real = AudiobookModule.group_manual_files

    def counting(self: AudiobookModule, root: Path, files: Sequence[Path]) -> Any:
        if len(files) > 1:
            grouped.append(len(files))
        return real(self, root, files)

    monkeypatch.setattr(AudiobookModule, "group_manual_files", counting)

    assert len(_listed(book.client, host.source)) == 5
    assert grouped == [5]
    chosen = [book.chosen(path) for path in paths]
    _preview(book.client, host.source, chosen)
    assert grouped == [5, 5]
    _run(book.client, host.source, chosen)
    assert grouped == [5, 5, 5]


def _films(host: Host) -> list[str]:
    """Film folders as a media server leaves them; the films' own paths."""

    films = []
    for number in range(4):
        folder = f"Film {number} (2001)"
        films.append(f"{folder}/Film {number} (2001).mkv")
        host.write(films[-1], b"film")
        host.write(f"{folder}/theme.mp3", b"theme")
        host.write(f"{folder}/theme-music/dune.mp3", b"theme")
        for track in range(3):
            host.write(f"{folder}/Soundtrack/{track:02} - Dune.mp3", b"song")
    return films


@pytest.mark.parametrize("scanned", ["", "films"])
def test_a_films_companion_audio_is_not_listed(host: Host, book: Book, scanned: str) -> None:
    films = _films(host)
    folder = host.source
    if scanned:
        folder = host.source.parent

    listed = _listed(book.client, folder)

    prefix = "incoming/" if scanned else ""
    assert [path for path in listed if not path.startswith(("library", "library.db"))] == [
        prefix + film for film in films
    ]
    assert _scan(book.client, folder)["truncated"] is False


def test_companions_count_toward_no_cap(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    films = _films(host)
    monkeypatch.setattr(solarr.imports.manual, "MAX_FILES", 4)

    scan = _scan(book.client, host.source)

    assert ([file["path"] for file in scan["files"]], scan["truncated"]) == (films, False)


def test_each_kind_of_file_is_capped_by_itself(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Films list as they did before audiobooks: the first ones found, to the cap."""

    for number in range(5):
        host.write(f"films/Film {number} (2001).mkv", b"film")
    paths = book.chapters(5, "books/Dune")
    monkeypatch.setattr(solarr.imports.manual, "MAX_FILES", 3)

    scan = _scan(book.client, host.source)

    listed = {file["path"]: file for file in scan["files"]}
    assert scan["truncated"] is True
    assert [path for path in listed if path.endswith(".mkv")] == [
        f"films/Film {number} (2001).mkv" for number in range(3)
    ]
    assert "stopped at 3 files" in listed[paths[0]]["reason"]
    assert listed[paths[0]]["proposal"]["status"] == "blocked"


def test_a_scan_reads_only_so_many_folders_once_one_kind_is_at_its_cap(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(4):
        host.write(f"a/Film {number} (2001).mkv", b"film")
    host.write("b/Dune.m4b", b"book")
    for empty in ("c", "d"):
        (host.source / empty).mkdir()
    host.write("e/Emma.m4b", b"book")
    monkeypatch.setattr(solarr.imports.manual, "MAX_FILES", 3)

    scan = _scan(book.client, host.source)

    # Films do not hide audio within three folders more; the fourth is not read.
    assert scan["truncated"] is True
    assert [file["path"] for file in scan["files"]] == [
        *(f"a/Film {number} (2001).mkv" for number in range(3)),
        "b/Dune.m4b",
    ]


def test_a_book_with_a_disc_past_the_folders_a_capped_scan_reads_is_blocked(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(4):
        host.write(f"a/Film {number} (2001).mkv", b"film")
    paths = [path for disc in range(1, 4) for path in book.chapters(1, f"b/CD{disc}")]
    monkeypatch.setattr(solarr.imports.manual, "MAX_FILES", 3)

    unit = _listed(book.client, host.source)[paths[0]]

    assert [part["path"] for part in unit["parts"]] == paths[:2]
    assert unit["proposal"]["status"] == "blocked"
    assert "may be missing" in unit["reason"]


def test_another_titles_file_at_one_chapters_destination_refuses_the_book(
    host: Host, book: Book
) -> None:
    paths = book.chapters(5)
    taken = book.destinations(5)[3]
    book.runtime.item_files.record(
        ItemFile(
            None,
            LibraryTarget("audiobook", "another"),
            "default",
            str(taken),
            "mp3-standard",
            Revision(),
            1,
            0,
            "other",
            None,
            datetime.now(UTC),
        )
    )

    [preview] = _preview(book.client, host.source, [book.chosen(paths[0])])

    assert preview["status"] == "blocked"
    assert preview["reason"] == (
        f"destination {taken} is already the recorded file of another title; refusing to replace it"
    )


def test_a_book_is_imported_and_checked_without_loading_records_for_every_chapter(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = book.chapters(12)
    loads: list[str] = []
    for name in ("list", "at_path"):
        real = getattr(ItemFileStore, name)

        def counted(*args: Any, _real: Any = real, _name: str = name, **kwargs: Any) -> Any:
            loads.append(_name)
            return _real(*args, **kwargs)

        monkeypatch.setattr(ItemFileStore, name, counted)

    [result] = _run(book.client, host.source, [book.chosen(paths[0])])["results"]
    assert result["status"] == "imported", result["message"]
    assert len(loads) < 12, loads
    loads.clear()

    [preview] = _preview(book.client, host.source, [book.chosen(paths[0])])

    assert preview["status"] == "already_imported"
    assert len(loads) < 12, loads


@pytest.mark.parametrize(
    "path",
    ["Film (2001)/theme.mp3", "Film (2001)/Soundtrack/01.mp3", "Film (2001)/OST/x/01.mp3"],
)
def test_a_companion_named_by_hand_is_refused(host: Host, book: Book, path: str) -> None:
    host.write("Film (2001)/Film (2001).mkv", b"film")
    host.write(path, b"audio")

    for paths in (None, [path]):
        [preview] = _preview(book.client, host.source, [book.chosen(path, paths)])
        assert preview["status"] == "blocked"
        assert "companion" in preview["reason"]


def test_audio_beside_a_video_in_the_scanned_folder_is_listed_but_not_proposed(
    host: Host, book: Book
) -> None:
    host.write("Film (2001).mkv", b"film")
    host.write("Dune.mp3", b"audio")

    unit = _listed(book.client, host.source)["Dune.mp3"]

    assert (unit["proposal"], unit["match"]) == (None, "ambiguous")
    assert unit["reason"]
    [preview] = _preview(book.client, host.source, [book.chosen("Dune.mp3")])
    assert preview["status"] == "ready"


@pytest.mark.parametrize("video", ["Dune/CD1/interview.mp4", "Dune/interview.mp4"])
def test_a_book_beside_a_video_keeps_all_its_discs_and_is_not_proposed(
    host: Host, book: Book, video: str
) -> None:
    paths = [*book.chapters(2, "Dune/CD1"), *book.chapters(2, "Dune/CD2")]
    host.write(video, b"film")

    [unit] = [one for one in _listed(book.client, host.source).values() if one["parts"]]

    assert [part["path"] for part in unit["parts"]] == paths
    assert (unit["proposal"], unit["match"]) == (None, "ambiguous")
    assert [candidate["target"] for candidate in unit["candidates"]] == [book.name]
    assert "beside a video" in unit["reason"]
    [preview] = _preview(book.client, host.source, [book.chosen(paths[2])])
    assert preview["status"] == "blocked"
    [preview] = _preview(book.client, host.source, [book.chosen(paths[0], paths)])
    assert preview["status"] == "ready", preview["reason"]
    assert len(preview["destinations"]) == 4


def test_companions_of_no_title_are_left_out_and_cost_films_nothing(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    films = []
    for number in range(2):
        folder = f"Film {number} (2001)"
        films.append(f"{folder}/Film {number} (2001).mkv")
        host.write(films[-1], b"film")
        for track in range(3):
            host.write(f"{folder}/Extras/{track:02} - Song.mp3", b"song")
    monkeypatch.setattr(solarr.imports.manual, "MAX_FILES", 2)

    scan = _scan(book.client, host.source)

    assert ([file["path"] for file in scan["files"]], scan["truncated"]) == (films, False)


def test_a_book_beside_a_video_is_never_cut_short_by_the_cap(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [*book.chapters(3, "Dune/CD1"), *book.chapters(2, "Dune/CD2")]
    host.write("Dune/CD1/interview.mp4", b"film")
    monkeypatch.setattr(solarr.imports.manual, "MAX_FILES", 2)

    scan = _scan(book.client, host.source)

    [unit] = [file for file in scan["files"] if file["path"].endswith(".mp3")]
    assert unit["proposal"] is None
    assert "may be missing" in unit["reason"]
    [preview] = _preview(book.client, host.source, [book.chosen(paths[-2], paths[-2:])])
    assert preview["status"] == "blocked"
    assert "may be missing" in preview["reason"]


@pytest.mark.parametrize("name", ["theme-music", "Soundtrack", "soundtracks", "OST"])
def test_a_theme_or_soundtrack_is_ignored_only_beside_a_video(
    host: Host, book: Book, name: str
) -> None:
    host.write(f"{name}/Dune.m4b", b"book")
    host.write("Dune/Theme.m4b", b"book")

    assert sorted(_listed(book.client, host.source)) == sorted(
        ["Dune/Theme.m4b", f"{name}/Dune.m4b"]
    )

    host.write("Film (2001).mkv", b"film")
    host.write("Dune/Film (2001).mkv", b"film")

    assert sorted(_listed(book.client, host.source)) == ["Dune/Film (2001).mkv", "Film (2001).mkv"]


@pytest.mark.parametrize(
    "loose",
    [("Dune.mp3", "Emma.mp3"), ("Dune.mp3", "Dune 2.mp3"), ("Dune.mp3",)],
    ids=["two", "sequel", "whole book"],
)
def test_other_names_beside_disc_folders_are_not_proposed(
    host: Host, book: Book, loose: tuple[str, ...]
) -> None:
    for name in (*loose, "Part 1/x.mp3"):
        host.write(f"Dune/{name}", b"x")

    [unit] = _scan(book.client, host.source)["files"]

    assert len(unit["parts"]) == len(loose) + 1
    assert unit["proposal"] is None
    assert unit["reason"]


def test_a_numbered_introduction_beside_disc_folders_is_a_chapter(host: Host, book: Book) -> None:
    host.write("Dune/00 - Introduction.mp3", b"x")
    book.chapters(2, "Dune/CD1")

    [unit] = _scan(book.client, host.source)["files"]

    assert (len(unit["parts"]), unit["proposal"]["status"]) == (3, "ready")


def test_a_video_above_the_scanned_folder_hides_nothing(host: Host, book: Book) -> None:
    host.write("Film (2001).mkv", b"film")
    host.write("soundtracks/Dune/01.mp3", b"x")

    listed = _scan(book.client, host.source / "soundtracks")["files"]

    assert len(listed) == 1


def test_chapters_beside_disc_folders_stay_one_book(host: Host, book: Book) -> None:
    book.chapters(2)
    book.chapters(2, "Dune/CD2")

    [unit] = _scan(book.client, host.source)["files"]

    assert (len(unit["parts"]), unit["proposal"]["status"]) == (4, "ready")


# -- copies and files already in place ---------------------------------------


def test_identical_copies_at_the_destinations_are_adopted(host: Host, book: Book) -> None:
    paths = book.chapters(2)
    book.folder.mkdir(parents=True)
    for number, path in enumerate(book.destinations(2), 1):
        path.write_bytes(f"chapter {number}".encode())
    before = [path.stat().st_ino for path in book.destinations(2)]

    [unit] = _scan(book.client, host.source)["files"]
    assert "adopted only if identical" in unit["proposal"]["reason"]
    [preview] = _preview(book.client, host.source, [book.chosen(paths[0])])
    assert preview["status"] == "ready", preview["reason"]
    [result] = _run(book.client, host.source, [book.chosen(paths[0])])["results"]

    assert result["status"] == "imported", result["message"]
    assert [path.stat().st_ino for path in book.destinations(2)] == before
    assert sorted(book.folder.iterdir()) == book.destinations(2)
    assert all((host.source / path).exists() for path in paths)
    assert _run(book.client, host.source, [book.chosen(paths[0])])["already_imported"] == 1


def test_an_adopted_copy_that_changes_is_not_recorded(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = book.chapters(2)
    book.folder.mkdir(parents=True)
    copy = book.destinations(2)[0]
    copy.write_bytes(b"chapter 1")
    units = book.service._imports.units
    real = UnitImports.publish_manual

    def meanwhile(*args: Any) -> Any:
        copy.write_bytes(b"chapter X")
        return real(units, *args)

    monkeypatch.setattr(units, "publish_manual", meanwhile)

    [result] = _run(book.client, host.source, [book.chosen(paths[0])])["results"]

    assert (result["status"], book.recorded()) == ("failed", [])
    assert "changed" in result["message"]
    assert copy.read_bytes() == b"chapter X"
    assert not book.destinations(2)[1].exists()


def _shelved(book: Book, count: int = 3) -> tuple[list[str], list[Path]]:
    """Chapters lying in the book's folder under names of their own."""

    book.folder.mkdir(parents=True)
    files = [book.folder / f"{number:02}.mp3" for number in range(1, count + 1)]
    for number, path in enumerate(files, 1):
        path.write_bytes(f"chapter {number}".encode())
    return [path.relative_to(book.host.library).as_posix() for path in files], files


def test_chapters_already_in_the_books_folder_are_recorded_where_they_are(
    host: Host, book: Book
) -> None:
    paths, files = _shelved(book)
    present = [str(path) for path in files]
    before = {path: path.stat().st_mtime_ns for path in book.folder.iterdir()}

    [unit] = _scan(book.client, host.library)["files"]
    assert unit["proposal"]["destinations"] == present
    [preview] = _preview(book.client, host.library, [book.chosen(paths[0])])
    assert (preview["status"], preview["destinations"]) == ("ready", present)
    [result] = _run(book.client, host.library, [book.chosen(paths[0])])["results"]

    assert (result["status"], result["destinations"]) == ("imported", present), result
    assert {path: path.stat().st_mtime_ns for path in book.folder.iterdir()} == before
    assert _phases(book) == []
    [recorded] = book.recorded()
    assert recorded.parts == tuple(
        ItemFilePart(path, "primary", 9, number) for number, path in enumerate(present, 1)
    )
    again = _run(book.client, host.library, [book.chosen(paths[0])])
    assert again["already_imported"] == 1, again
    [unit] = _scan(book.client, host.library)["files"]
    assert unit["proposal"]["status"] == "already_imported"


def _one_file(book: Book, name: str = "Audiobook.m4b") -> tuple[str, Path]:
    """A book of one file, lying in its folder under a name of its own."""

    path = book.folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"the whole book")
    return path.relative_to(book.host.library).as_posix(), path


@pytest.mark.parametrize("name", ["Audiobook.m4b", "Audiobook.mp3", "CD1/Audiobook.mp3"])
def test_a_book_of_one_file_in_its_folder_is_recorded_where_it_is(
    host: Host, book: Book, name: str
) -> None:
    path, file = _one_file(book, name)
    before = file.stat()
    request = [book.chosen(path)]

    [unit] = _scan(book.client, host.library)["files"]
    assert (unit["proposal"]["status"], unit["proposal"]["destination"]) == ("ready", str(file))
    [preview] = _preview(book.client, host.library, request)
    assert (preview["status"], preview["destination"]) == ("ready", str(file))
    [result] = _run(book.client, host.library, request)["results"]

    assert (result["status"], result["destination"]) == ("imported", str(file)), result
    assert result["message"] == "imported; the file stays where it is"
    assert [one for one in book.folder.rglob("*") if one.is_file()] == [file]
    after = file.stat()
    assert (after.st_ino, after.st_nlink, after.st_mtime_ns) == (
        before.st_ino,
        1,
        before.st_mtime_ns,
    )
    [recorded] = book.recorded()
    assert (recorded.path, recorded.size, recorded.release_title) == (str(file), 14, file.name)
    assert _run(book.client, host.library, request)["already_imported"] == 1
    [unit] = _scan(book.client, host.library)["files"]
    assert unit["proposal"]["status"] == "already_imported"


def test_scanning_the_books_own_folder_records_its_one_file_where_it_is(
    host: Host, book: Book
) -> None:
    _, file = _one_file(book)

    [result] = _run(book.client, book.folder, [book.chosen(file.name)])["results"]

    assert (result["status"], result["destination"]) == ("imported", str(file)), result
    assert list(book.folder.iterdir()) == [file]


def test_an_identical_copy_under_the_books_own_name_is_the_one_recorded(
    host: Host, book: Book
) -> None:
    path, file = _one_file(book)
    named = book.folder / "Dune.m4b"
    os.link(file, named)
    request = [book.chosen(path)]

    assert _run(book.client, host.library, request)["imported"] == 1

    assert [one.path for one in book.recorded()] == [str(named)]
    assert _run(book.client, host.library, request)["already_imported"] == 1
    assert sorted(book.folder.iterdir()) == [file, named]


def test_another_file_never_takes_the_place_of_the_one_under_the_books_own_name(
    host: Host, book: Book
) -> None:
    _, other = _one_file(book, "Dune - Sample.m4b")
    named = book.folder / "Dune.m4b"
    named.write_bytes(b"the real book")
    units = _scan(book.client, host.library)["files"]
    assert len(units) == 2
    # Named last, so nothing is recorded yet when the other one is imported.
    paths = [path.relative_to(host.library).as_posix() for path in (other, named)]

    results = _run(book.client, host.library, [book.chosen(path) for path in paths])["results"]

    assert [one["status"] for one in results] == ["failed", "imported"], results
    assert "refusing to overwrite" in results[0]["message"]
    assert [one.path for one in book.recorded()] == [str(named)]


def test_a_book_recorded_where_it_is_stays_so_when_its_own_name_is_taken(
    host: Host, book: Book
) -> None:
    path, file = _one_file(book)
    assert _run(book.client, host.library, [book.chosen(path)])["imported"] == 1
    (book.folder / "Dune.m4b").write_bytes(b"something else")

    assert _run(book.client, host.library, [book.chosen(path)])["already_imported"] == 1
    assert [one.path for one in book.recorded()] == [str(file)]


def test_a_book_of_one_file_in_its_folder_can_be_organized_later(host: Host, book: Book) -> None:
    path, file = _one_file(book)
    assert _run(book.client, host.library, [book.chosen(path)])["imported"] == 1

    organized = book.client.post(
        "/api/v1/file-organization/preview",
        headers=HEADERS,
        json={"target": {"owner": book.target.owner, "key": book.target.key}},
    )

    assert organized.status_code == 200, organized.text
    [move] = organized.json()["entries"]
    assert (move["status"], move["destination"]) == ("ready", str(book.folder / "Dune.m4b")), move
    assert file.exists()


def test_chapters_in_the_books_folder_keep_the_order_their_tags_give(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, files = _shelved(book)
    _probe(book, monkeypatch, {f"{n:02}.mp3": (("track", str(4 - n)),) for n in (1, 2, 3)})

    [result] = _run(book.client, host.library, [book.chosen(paths[0])])["results"]

    assert result["destinations"] == [str(path) for path in files[::-1]]


def test_files_only_partly_in_the_books_folder_are_refused(host: Host, book: Book) -> None:
    paths, files = _shelved(book, 1)
    (host.library / "elsewhere.mp3").write_bytes(b"chapter 2")
    group = [paths[0], "elsewhere.mp3"]

    [preview] = _preview(book.client, host.library, [book.chosen(group[0], group)])
    [result] = _run(book.client, host.library, [book.chosen(group[0], group)])["results"]

    assert (preview["status"], result["status"]) == ("blocked", "failed")
    assert "in one place first" in preview["reason"]
    assert result["message"] == preview["reason"]
    assert list(book.folder.iterdir()) == files
    assert book.recorded() == []


def test_a_file_already_at_its_destination_is_adopted_beside_one_outside(
    host: Host, book: Book
) -> None:
    book.folder.mkdir(parents=True)
    first, second = book.destinations(2)
    first.write_bytes(b"chapter 1")
    (host.library / "02 - Dune.mp3").write_bytes(b"chapter 2")
    group = [first.relative_to(host.library).as_posix(), "02 - Dune.mp3"]

    [result] = _run(book.client, host.library, [book.chosen(group[0], group)])["results"]

    assert result["status"] == "imported", result["message"]
    assert result["destinations"] == [str(first), str(second)]
    assert sorted(book.folder.iterdir()) == [first, second]


@pytest.mark.parametrize(
    ("meanwhile", "said"),
    [
        ("changed", "changed"),
        ("gone", "failed"),
        ("recorded", "another title"),
        ("unfinished", "unfinished"),
        ("busy", "being organized"),
        ("retargeted", "target changed"),
    ],
)
def test_recording_in_place_holds_only_while_nothing_has_changed(
    host: Host, book: Book, monkeypatch: pytest.MonkeyPatch, meanwhile: str, said: str
) -> None:
    paths, files = _shelved(book)
    real = book.service._record_in_place

    def change(*args: Any) -> None:
        if meanwhile == "changed":
            files[1].write_bytes(b"something longer than before")
        elif meanwhile == "gone":
            files[1].unlink()
        elif meanwhile == "recorded":
            other = LibraryTarget("movie", "other")
            book.runtime.item_files.record(
                ItemFile(
                    None,
                    other,
                    "default",
                    str(files[1]),
                    "unknown",
                    Revision(),
                    9,
                    0,
                    "x",
                    None,
                    datetime.now(UTC),
                )
            )
        elif meanwhile == "retargeted":
            elsewhere = book.host.library / "Elsewhere"
            monkeypatch.setattr(
                book.service._imports,
                "import_destinations",
                lambda _target, files, **_kwargs: tuple(
                    elsewhere / f"{name.name}{suffix}" for name, suffix in files
                ),
            )
        elif meanwhile == "busy":
            reason = "the title's files are being organized"
            monkeypatch.setattr(book.service._imports.units, "busy", lambda _target: reason)
        else:
            units = book.service._imports.units
            entry = cast(Any, type("Open", (), {}))()
            entry.target, entry.phase, entry.inventory_json = book.target, "publishing", None
            entry.root_path, entry.message = str(host.library), "stopped"
            entry.is_manual = True
            monkeypatch.setattr(units, "open_entries", lambda: (entry,))
        real(*args)

    monkeypatch.setattr(book.service, "_record_in_place", change)

    [result] = _run(book.client, host.library, [book.chosen(paths[0])])["results"]

    assert result["status"] == "failed", result
    assert said in result["message"]
    assert book.recorded() == []


@pytest.mark.parametrize(
    "folder",
    # The last states another ASIN above the book's folder, so only that folder names it.
    ["Dune", "Dune (2007) {Scott Brick}", "Rips [B000000000]/new/Dune"],
)
def test_a_folder_naming_the_book_gives_its_bare_files_a_target(
    host: Host, book: Book, folder: str
) -> None:
    host.write(f"{folder}/01.mp3", b"x")

    [unit] = _scan(book.client, host.source)["files"]

    assert [candidate["target"] for candidate in unit["candidates"]] == [book.name]
