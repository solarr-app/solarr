"""Subtitle files follow their video (ADR-0069).

Upstream (Sonarr/Radarr ``develop``, ``Extras/``): ``ImportExtraFiles`` off and
``ExtraFileExtensions`` ``srt`` by default; ``SubtitleService.ImportFiles``
matches a subtitle by its name starting with the video's, by naming the same
episodes (or title and year), or as every subtitle of a folder holding one
video, and names it ``<video>[.copy][.iso][.tags]<ext>``; extra files are
renamed with their video and recycled when it is deleted or upgraded.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.files.records import ItemFile
from solarr.files.subtitle_files import (
    ExtraFileConfiguration,
    ExtraFileSettings,
    matching_subtitles,
    place_subtitles,
    renamed_subtitle,
    subtitles_of,
)
from solarr.library.file_organization import _rename_subtitles
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionState
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus

from . import test_pack_import as pack
from .test_acquisition import Pipeline, _build_pipeline
from .test_file_organization_safety import (
    HEADERS,
    SafetyHost,
    _apply,
    _preview,
    _terminal,
)
from .test_library_file_removal import MOVIE, SERIES, _file, _service
from .test_manual_import import Host

MOVIE_TARGET = LibraryTarget("movie", "blade-runner")
_RELEASE = "Blade.Runner.1982.1080p.BluRay.x264-GRP"
_ON = ExtraFileConfiguration(True, "srt, ass")


class _Settings:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value


def _touch(path: Path, content: bytes = b"") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


# -- settings ------------------------------------------------------------------


def test_settings_default_to_upstreams_and_normalize_as_it_does() -> None:
    settings = ExtraFileSettings(_Settings())

    assert settings.current() == ExtraFileConfiguration(False, "srt")
    saved = settings.update(ExtraFileConfiguration(True, " .SRT, ass ,,srt, .vtt"))

    assert saved == ExtraFileConfiguration(True, "srt, ass, vtt")
    assert settings.current() == saved
    assert saved.suffixes == {".srt", ".ass", ".vtt"}


def test_settings_refuse_an_extension_that_is_not_a_subtitle() -> None:
    settings = ExtraFileSettings(_Settings())

    with pytest.raises(ValueError, match="nfo"):
        settings.update(ExtraFileConfiguration(True, "srt, nfo"))
    assert settings.current() == ExtraFileConfiguration(False, "srt")


# -- matching and naming -----------------------------------------------------------


def test_a_name_starting_with_the_videos_or_naming_its_items_matches() -> None:
    video = Path("/dl/Show.S01E01.720p.mkv")
    by_name = Path("/dl/show.s01e01.720p.en.srt")
    by_items = Path("/dl/Subs/Show.S01E01.English.srt")
    other = Path("/dl/Show.S01E02.en.srt")

    matched = matching_subtitles(
        video,
        [by_name, by_items, other],
        names_same_items=lambda path: "S01E01" in path.name,
        only_video=False,
    )

    assert matched == [by_name, by_items]


def test_every_subtitle_is_the_only_videos_and_none_is_one_of_several() -> None:
    video = Path("/dl/Release/movie.mkv")
    subtitles = [Path("/dl/Release/Subs/English.srt"), Path("/dl/Release/Subs/French.srt")]

    def never(_path: Path) -> bool:
        return False

    alone = matching_subtitles(video, subtitles, names_same_items=never, only_video=True)
    shared = matching_subtitles(video, subtitles, names_same_items=never, only_video=False)

    assert (alone, shared) == (subtitles, [])


def test_placed_names_carry_copy_language_and_tags_as_upstreams(tmp_path: Path) -> None:
    video = tmp_path / "Movie (2020).mkv"
    sources = [
        Path("/dl/Subs/2_English.srt"),
        Path("/dl/Subs/3_English.srt"),
        Path("/dl/Movie.2020.en.forced.srt"),
        Path("/dl/Movie.2020.fre.ASS"),
        Path("/dl/Movie.2020.srt"),
        # Upstream unions the tags it reads, so a repeated one counts once.
        Path("/dl/Movie.2020.forced.de.forced.srt"),
    ]
    placed: list[tuple[str, str]] = []

    names, problems = place_subtitles(
        video, sources, lambda source, destination: placed.append((source.name, destination.name))
    )

    assert problems == []
    assert placed == [
        ("2_English.srt", "Movie (2020).1.en.srt"),
        ("3_English.srt", "Movie (2020).2.en.srt"),
        ("Movie.2020.en.forced.srt", "Movie (2020).en.forced.srt"),
        ("Movie.2020.fre.ASS", "Movie (2020).fr.ass"),
        ("Movie.2020.srt", "Movie (2020).srt"),
        ("Movie.2020.forced.de.forced.srt", "Movie (2020).de.forced.srt"),
    ]
    assert [name.name for name in names] == [destination for _source, destination in placed]


def test_a_failed_placement_is_noted_and_uses_up_no_copy_number(tmp_path: Path) -> None:
    video = tmp_path / "Movie (2020).mkv"
    sources = [Path("/dl/a.en.srt"), Path("/dl/b.en.srt"), Path("/dl/c.en.srt")]
    placed: list[str] = []

    def place(source: Path, destination: Path) -> None:
        if source.name == "a.en.srt":
            raise OSError("disk full")
        placed.append(destination.name)

    _names, problems = place_subtitles(video, sources, place)

    assert placed == ["Movie (2020).1.en.srt", "Movie (2020).2.en.srt"]
    assert problems == ["subtitle a.en.srt was not imported: disk full"]


def test_a_videos_subtitles_are_the_files_extending_its_name_only(tmp_path: Path) -> None:
    video = _touch(tmp_path / "Movie (2020).mkv")
    _touch(tmp_path / "Movie (2020) - Extended.mkv")
    _touch(tmp_path / "Movie (2020).Directors.Cut.mkv")
    own = [
        _touch(tmp_path / "Movie (2020).en.srt"),
        _touch(tmp_path / "Movie (2020).1.fr.forced.ass"),
    ]
    _touch(tmp_path / "Movie (2020).Directors.Cut.en.srt")
    _touch(tmp_path / "Movie (2020) - Extended.en.srt")
    _touch(tmp_path / "Movie (2020).nfo")
    (tmp_path / "Movie (2020).de.srt").symlink_to(own[0])

    assert subtitles_of(video) == sorted(own)
    assert subtitles_of(tmp_path / "Missing" / "Movie.mkv") == []
    assert renamed_subtitle(video, tmp_path / "S" / "Film.mkv", own[1]) == (
        tmp_path / "S" / "Film.1.fr.forced.ass"
    )


def test_videos_sharing_one_name_claim_no_subtitle(tmp_path: Path) -> None:
    # Which of ``Movie.avi`` and ``Movie.mkv`` a subtitle is for cannot be
    # told; deleting either must not take the other's.
    video = _touch(tmp_path / "Movie.mkv")
    _touch(tmp_path / "Movie.avi")
    _touch(tmp_path / "Movie.en.srt")

    assert subtitles_of(video) == []


def test_an_unreadable_folder_has_no_subtitles_and_raises_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "Locked"
    video = _touch(folder / "Movie.mkv")
    _touch(folder / "Movie.en.srt")
    folder.chmod(0)
    try:
        if os.access(folder, os.R_OK):
            pytest.skip("permissions are not enforced for this user")
        assert subtitles_of(video) == []
    finally:
        folder.chmod(0o755)


# -- the completed-download import -----------------------------------------------


def _complete(
    pipeline: Pipeline, monkeypatch: pytest.MonkeyPatch, names: dict[str, bytes]
) -> list[Path]:
    files = [_touch(pipeline.downloads / _RELEASE / name, data) for name, data in names.items()]

    def status(_client: str, handle: DownloadHandle, **_kwargs: object) -> DownloadStatus:
        return DownloadStatus(
            handle, DownloadState.COMPLETED, "complete", tuple(str(path) for path in files)
        )

    pipeline.channel.scripts[("client", "status")] = lambda call: status(
        call.generation.instance, cast(DownloadHandle, call.arguments[0])
    )
    return files


def _movie_folder(pipeline: Pipeline) -> Path:
    return pipeline.library_root / "Blade Runner (1982)"


def _remove_subtitles(_target: LibraryTarget, recorded: str) -> list[str]:
    for subtitle in subtitles_of(Path(recorded)):
        subtitle.unlink()
    return []


def test_an_import_places_the_releases_subtitles_beside_the_video(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = _build_pipeline(tmp_path, extra_files=lambda: _ON)
    record = pipeline.service.start(MOVIE_TARGET, ("default",))
    _complete(
        pipeline,
        monkeypatch,
        {
            f"{_RELEASE}.mkv": b"video",
            f"{_RELEASE}.en.srt": b"english",
            # Named for the same title and year, not for the video's name.
            "Subs/Blade.Runner.1982.French.srt": b"french",
            # Neither: the video's own subtitle matched, so the only-video
            # rule does not apply (upstream's order).
            "Subs/German.srt": b"german",
            "Subs/Spanish.vtt": b"not a wanted extension",
            f"{_RELEASE}.nfo": b"not a subtitle",
        },
    )

    imported = pipeline.imports.import_completed(record.id)

    folder = _movie_folder(pipeline)
    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    assert sorted(path.name for path in folder.iterdir()) == [
        "Blade Runner (1982).en.srt",
        "Blade Runner (1982).fr.srt",
        "Blade Runner (1982).mkv",
    ]
    assert (folder / "Blade Runner (1982).en.srt").read_bytes() == b"english"
    # Placed as the video is, never moved: the transfer keeps seeding.
    assert (pipeline.downloads / _RELEASE / "Subs" / "Blade.Runner.1982.French.srt").exists()


def test_a_linked_or_unreadable_subtitle_is_skipped_and_the_import_completes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = _build_pipeline(tmp_path, extra_files=lambda: _ON)
    record = pipeline.service.start(MOVIE_TARGET, ("default",))
    secret = _touch(tmp_path / "secret.txt", b"host secret")
    files = _complete(pipeline, monkeypatch, {f"{_RELEASE}.mkv": b"video"})
    # A client can write a symlink into a transfer; following it would copy
    # any file this host can read into the library.
    link = pipeline.downloads / _RELEASE / f"{_RELEASE}.en.srt"
    link.symlink_to(secret)
    locked = _touch(pipeline.downloads / _RELEASE / "Subs" / f"{_RELEASE}.fr.srt", b"fr")
    locked.parent.chmod(0)
    files += [link, locked]
    try:
        imported = pipeline.imports.import_completed(record.id)
    finally:
        locked.parent.chmod(0o755)

    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    assert [path.name for path in _movie_folder(pipeline).iterdir()] == ["Blade Runner (1982).mkv"]


def test_nothing_but_the_video_is_imported_while_the_setting_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = _build_pipeline(tmp_path, extra_files=lambda: ExtraFileConfiguration(False, "srt"))
    record = pipeline.service.start(MOVIE_TARGET, ("default",))
    _complete(pipeline, monkeypatch, {f"{_RELEASE}.mkv": b"video", f"{_RELEASE}.en.srt": b"en"})

    pipeline.imports.import_completed(record.id)

    assert [path.name for path in _movie_folder(pipeline).iterdir()] == ["Blade Runner (1982).mkv"]


def test_an_upgrade_under_the_same_name_replaces_the_old_releases_subtitles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline = _build_pipeline(
        tmp_path, extra_files=lambda: _ON, remove_subtitles=_remove_subtitles
    )
    folder = _movie_folder(pipeline)
    video = _touch(folder / "Blade Runner (1982).mkv", b"old video")
    _touch(folder / "Blade Runner (1982).de.srt", b"bazarr wrote this")
    _touch(folder / "Blade Runner (1982).en.srt", b"old english")
    pipeline.files.record(ItemFile(None, MOVIE_TARGET, "default", str(video), "sdtv"))
    record = pipeline.service.start(MOVIE_TARGET, ("default",))
    _complete(
        pipeline, monkeypatch, {f"{_RELEASE}.mkv": b"new video", f"{_RELEASE}.en.srt": b"new"}
    )

    imported = pipeline.imports.import_completed(record.id)
    again = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert again == imported
    assert sorted(path.name for path in folder.iterdir()) == [
        "Blade Runner (1982).en.srt",
        "Blade Runner (1982).mkv",
    ]
    assert (folder / "Blade Runner (1982).en.srt").read_bytes() == b"new"


def test_each_video_of_a_pack_takes_only_its_own_subtitles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = pack._pipeline(tmp_path, extra_files=lambda: _ON)
    record = pack._grab(pipeline, pack._KEYS[:2])
    names = pack._episodes(1, 2)
    names |= {
        "Pack.Show.S01E01.1080p.BluRay.x264-GRP.en.srt": 10,
        "Subs/Pack.Show.S01E02.English.srt": 10,
        # A pack's loose subtitle names no video: several share the folder.
        "Subs/English.srt": 10,
    }
    pack._complete(pipeline, monkeypatch, names)

    imported = pipeline.imports.import_completed(record.id)

    season = pack._season(pipeline)
    assert imported.state is AcquisitionState.IMPORTED
    assert sorted(path.name for path in season.iterdir()) == [
        "Pack Show - S01E01.en.srt",
        "Pack Show - S01E01.mkv",
        "Pack Show - S01E02.en.srt",
        "Pack Show - S01E02.mkv",
    ]


# -- deletion --------------------------------------------------------------------


def test_deleting_a_video_deletes_its_subtitles_and_no_other_videos(tmp_path: Path) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    folder = tmp_path / "media" / "Film"
    video = _touch(folder / "Film (2026).mkv")
    own = _touch(folder / "Film (2026).en.srt")
    other = _touch(folder / "Film (2026) - Extended.en.srt")
    loose = _touch(folder / "English.srt")
    files.record(_file(MOVIE, "default", video))

    outcome = removals.remove_item_file(MOVIE, "default", delete_file=True)

    assert outcome.status == "deleted"
    assert not video.exists() and not own.exists()
    assert other.exists() and loose.exists()


def test_a_file_shared_by_several_items_takes_its_subtitles_with_the_last(
    tmp_path: Path,
) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    folder = tmp_path / "media" / "Show"
    shared = _touch(folder / "Show - S01E01-E02.mkv")
    own = _touch(folder / "Show - S01E01-E02.en.srt")
    files.record(_file(SERIES, "s01e01", shared))
    files.record(_file(SERIES, "s01e02", shared))

    assert removals.remove_item_file(SERIES, "s01e01", delete_file=True).status == "failed"
    assert own.exists()
    whole = removals.remove_owned(SERIES, delete_files=True)

    assert [outcome.status for outcome in whole.files] == ["deleted", "already_missing"]
    assert not shared.exists() and not own.exists()


def test_forgetting_a_record_deletes_no_subtitle(tmp_path: Path) -> None:
    removals, _library, files, _writes = _service(tmp_path)
    folder = tmp_path / "media" / "Film"
    video = _touch(folder / "Film (2026).mkv")
    own = _touch(folder / "Film (2026).en.srt")
    files.record(_file(MOVIE, "default", video))

    assert removals.remove_item_file(MOVIE, "default").status == "preserved"
    assert own.exists()


def test_a_replaced_videos_subtitles_are_removed_but_never_through_a_link(
    tmp_path: Path,
) -> None:
    removals, _library, _files, _writes = _service(tmp_path)
    folder = tmp_path / "media" / "Film"
    video = _touch(folder / "Film (2026).avi")
    own = _touch(folder / "Film (2026).en.srt")
    outside = tmp_path / "elsewhere.srt"
    _touch(outside)
    (folder / "Film (2026).de.srt").symlink_to(outside)

    assert removals.remove_superseded(MOVIE, str(video)) is True
    assert own.exists()
    assert removals.remove_subtitles(MOVIE, str(video)) == []
    assert not own.exists()
    # A link is not a regular file, so it is not the video's to delete.
    assert outside.exists() and (folder / "Film (2026).de.srt").is_symlink()


# -- organization ----------------------------------------------------------------


def test_organizing_renames_the_subtitles_with_their_video(host: SafetyHost) -> None:
    with host.start() as client:
        host.seed(client)
        english = _touch(host.target / "Legacy Show Name.en.srt", b"english")
        forced = _touch(host.target / "Legacy Show Name.fr.forced.ass", b"forced")
        blocker = _touch(host.target / "Legacy Show Name.de.srt", b"german")
        operation = _preview(client)
        destination = Path(operation["entries"][0]["destination"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        taken = _touch(destination.with_name(f"{destination.stem}.de.srt"), b"already here")
        _apply(client, operation)
        finished = _terminal(client, operation["id"])

    [entry] = finished["entries"]
    assert finished["state"] == "completed"
    assert entry["message"] == (
        f"organized; subtitle {blocker.name} kept its name: {taken.name} already exists"
    )
    assert destination.with_name(f"{destination.stem}.en.srt").read_bytes() == b"english"
    assert destination.with_name(f"{destination.stem}.fr.forced.ass").read_bytes() == b"forced"
    assert not english.exists() and not forced.exists()
    assert blocker.read_bytes() == b"german" and taken.read_bytes() == b"already here"


def test_an_interrupted_subtitle_rename_is_finished_on_retry(tmp_path: Path) -> None:
    old = tmp_path / "Old.mkv"
    new = _touch(tmp_path / "New" / "New.mkv")
    subtitle = _touch(tmp_path / "Old.en.srt", b"english")
    # Linked under its new name, then interrupted before the old was dropped.
    os.link(subtitle, new.with_name("New.en.srt"))

    assert _rename_subtitles(old, new) == []
    assert not subtitle.exists()
    assert new.with_name("New.en.srt").read_bytes() == b"english"


@pytest.fixture
def host(tmp_path: Path) -> SafetyHost:
    return SafetyHost.create(tmp_path)


# -- the reviewed import and the native API -------------------------------------


def test_a_reviewed_import_places_subtitles_without_replacing_anything(tmp_path: Path) -> None:
    reviewed = Host(tmp_path)
    source = reviewed.write("Heat.1995/Heat.1995.1080p.BluRay.x264-GRP.mkv", b"heat")
    reviewed.write("Heat.1995/Heat.1995.1080p.BluRay.x264-GRP.en.srt", b"english")
    reviewed.write("Heat.1995/Subs/Heat.1995.1080p.BluRay.x264-GRP.fr.srt", b"french")
    folder = reviewed.library / "Heat (1995)"
    _touch(folder / "Heat (1995).fr.srt", b"kept")
    body: dict[str, Any] = {
        "key": "heat",
        "title": "Heat",
        "year": 1995,
        "editions": [{"key": "default", "is_default": True}],
    }
    with reviewed.start() as client:
        assert client.post("/api/v1/movies", headers=HEADERS, json=body).status_code == 200
        saved = client.put(
            "/api/v1/settings/extra-files",
            headers=HEADERS,
            json={"import_extra_files": True, "extensions": "srt"},
        )
        request = {
            "folder": str(reviewed.source),
            "files": [
                {
                    "path": source.relative_to(reviewed.source).as_posix(),
                    "target": "movie/heat",
                    "item_keys": ["default"],
                }
            ],
        }
        response = client.post("/api/v1/manual-import", headers=HEADERS, json=request)
        retried = client.post("/api/v1/manual-import", headers=HEADERS, json=request)

    assert saved.status_code == 200, saved.text
    assert response.status_code == 200, response.text
    [result] = response.json()["results"]
    assert result["status"] == "imported"
    assert result["message"] == (
        "imported; subtitle Heat.1995.1080p.BluRay.x264-GRP.fr.srt was not imported: "
        f"a file already exists at {folder / 'Heat (1995).fr.srt'}"
    )
    assert (folder / "Heat (1995).en.srt").read_bytes() == b"english"
    assert (folder / "Heat (1995).fr.srt").read_bytes() == b"kept"
    assert retried.status_code == 200, retried.text
    # A retry finds the subtitle it placed and notes only the one it refused.
    [again] = retried.json()["results"]
    assert (again["status"], again["message"]) == (
        "already_imported",
        (
            "already imported at this destination; subtitle Heat.1995.1080p.BluRay.x264-GRP.fr.srt "
            f"was not imported: a file already exists at {folder / 'Heat (1995).fr.srt'}"
        ),
    )


def test_the_native_api_reads_and_saves_extra_file_settings(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        before = client.get("/api/v1/settings/extra-files", headers=HEADERS)
        saved = client.put(
            "/api/v1/settings/extra-files",
            headers=HEADERS,
            json={"import_extra_files": True, "extensions": ".SRT,ass"},
        )
        refused = client.put(
            "/api/v1/settings/extra-files",
            headers=HEADERS,
            json={"import_extra_files": True, "extensions": "srt, exe"},
        )
        reread = client.get("/api/v1/settings/extra-files", headers=HEADERS)

    assert before.json() == {"import_extra_files": False, "extensions": "srt"}
    assert saved.json() == {"import_extra_files": True, "extensions": "srt, ass"}
    assert refused.status_code == 422, refused.text
    assert reread.json() == {"import_extra_files": True, "extensions": "srt, ass"}
