"""A completed season pack imports each video as its own episodes' file (ADR-0061).

Sonarr ``develop`` @ cab419a: ``ImportDecisionMaker`` parses every file of a
download and matches it to its episodes, ``NotSampleSpecification`` rejects
samples, ``MatchesGrabSpecification`` rejects a file naming an episode the grab
did not cover, ``UpgradeSpecification`` rejects a file not upgrading its
episodes' present files, ``ImportApprovedEpisodes`` imports each approved file
for its own episodes, and ``CompletedDownloadService`` reports what was not
imported ("One or more episodes expected in this release were not imported or
missing from the release").
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import cast

import pytest

import solarr.acquisition_import
from solarr.acquisition_import import STUCK_IMPORT_AFTER
from solarr.events import EventBus, ImportCompleted
from solarr.files import ItemFile
from solarr.media import EpisodeRecord, LibraryTarget, MediaItem, TitleAlias, TvRecord
from solarr.queue import AcquisitionRecord, AcquisitionState, ImportFailure
from solarr.storage import (
    ImportJournalStore,
    LibraryStore,
    create_library_engine,
    migrate,
)
from solarr.storage.import_journal import JournalPart
from solarr.subtitle_files import ExtraFileConfiguration
from solarr_parser import InterpretationShape
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus

from .test_acquisition import Pipeline, Seams, _build_pipeline

SHOW = LibraryTarget("tv", "pack-show")
_KEYS = tuple(f"s01e{number:02d}" for number in range(1, 11))
_PACK = "Pack.Show.S01.1080p.BluRay.x264-GRP"
_EPISODE = "Pack.Show.S01E05.1080p.BluRay.x264-GRP"
_SIZE = 4096


def _pipeline(
    tmp_path: Path,
    title: str = _PACK,
    extra_files: Callable[[], ExtraFileConfiguration] | None = None,
    seams: Seams | None = None,
) -> tuple[Pipeline, list[ImportCompleted]]:
    database = tmp_path / "library.db"
    migrate(database)
    seeding = LibraryStore(engine=create_library_engine(database))
    seeding.add_tv(
        TvRecord(
            SHOW,
            "Pack Show",
            (),
            tuple(
                EpisodeRecord(MediaItem(SHOW, key), 1, number, air_date=date(2020, 1, number))
                for number, key in enumerate(_KEYS, start=1)
            ),
        )
    )
    seeding.close()
    events = EventBus()
    imported: list[ImportCompleted] = []
    events.subscribe(ImportCompleted, imported.append)
    pipeline = _build_pipeline(
        tmp_path,
        catalog=f"titles:{title}",
        seed=False,
        events=events,
        extra_files=extra_files,
        seams=seams,
    )
    return pipeline, imported


def _complete(
    pipeline: Pipeline,
    monkeypatch: pytest.MonkeyPatch,
    names: dict[str, int],
    folder: str = _PACK,
) -> list[Path]:
    """Finish the transfer as ``names``: paths below the pack's folder, sparse sizes."""

    files: list[Path] = []
    for name, size in names.items():
        path = pipeline.downloads / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            handle.truncate(size)
        files.append(path)

    def status(_client: str, handle: DownloadHandle, **_kwargs: object) -> DownloadStatus:
        return DownloadStatus(
            handle, DownloadState.COMPLETED, "complete", tuple(str(path) for path in files)
        )

    pipeline.channel.scripts[("client", "status")] = lambda call: status(
        call.generation.instance, cast(DownloadHandle, call.arguments[0])
    )
    return files


def _episodes(*numbers: int, size: int = _SIZE) -> dict[str, int]:
    return {f"Pack.Show.S01E{number:02d}.1080p.BluRay.x264-GRP.mkv": size for number in numbers}


def _season(pipeline: Pipeline) -> Path:
    return pipeline.library_root / "Pack Show" / "Season 01"


def _grab(pipeline: Pipeline, keys: tuple[str, ...] = _KEYS) -> AcquisitionRecord:
    record = pipeline.service.start(SHOW, keys)
    assert record.state is AcquisitionState.GRABBED, record.rejections
    return record


def _paths(pipeline: Pipeline) -> dict[str, str]:
    present = (pipeline.files.get(SHOW, key) for key in _KEYS)
    return {item.item_key: item.path for item in present if item is not None}


def _removals() -> tuple[list[str], Seams]:
    """The paths the import supersedes, removed as the host's own removal would."""

    removed: list[str] = []

    def remove(_target: LibraryTarget, path: str) -> None:
        removed.append(path)
        Path(path).unlink()

    return removed, Seams(remove_file=remove)


def test_a_ten_episode_pack_imports_each_video_as_its_episode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, events = _pipeline(tmp_path)
    record = _grab(pipeline)
    assert record.item_keys == _KEYS
    sources = _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    imported = pipeline.imports.import_completed(record.id)

    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    expected = {
        key: str(_season(pipeline) / f"Pack Show - S01E{number:02d}.mkv")
        for number, key in enumerate(_KEYS, start=1)
    }
    assert _paths(pipeline) == expected
    assert imported.files == tuple(expected.values())
    for source, key in zip(sources, _KEYS, strict=True):
        assert Path(expected[key]).samefile(source)
    # One announcement per file, each for its own episode, as upstream raises
    # EpisodeImportedEvent per file.
    assert [(event.record.item_keys, event.source_path) for event in events] == [
        ((key,), str(source)) for key, source in zip(_KEYS, sources, strict=True)
    ]
    assert pipeline.imports.import_completed(record.id) == imported


def test_a_partial_pack_keeps_the_missing_episodes_files_and_reports_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removed, seams = _removals()
    pipeline, events = _pipeline(tmp_path, seams=seams)
    old = tmp_path / "old" / "Pack Show - S01E09.mkv"
    old.parent.mkdir()
    old.write_bytes(b"e09 hdtv")
    pipeline.files.record(ItemFile(None, SHOW, "s01e09", str(old), "hdtv-720p"))
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 9)))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert imported.message == (
        "import complete; one or more items expected in this release were not imported "
        "or missing from the release: S01E09, S01E10"
    )
    paths = _paths(pipeline)
    # The episode the pack had no file for keeps its present file, untouched.
    assert paths["s01e09"] == str(old) and old.read_bytes() == b"e09 hdtv"
    assert "s01e10" not in paths
    assert removed == []
    assert sorted(paths) == sorted(_KEYS[:9])
    assert len(imported.files) == 8
    assert [event.record.item_keys for event in events] == [(key,) for key in _KEYS[:8]]


def test_a_sample_and_files_the_release_does_not_name_are_never_imported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path)
    record = _grab(pipeline)
    _complete(
        pipeline,
        monkeypatch,
        _episodes(*range(1, 11))
        | {
            "Sample/pack.show.s01e01.sample.mkv": 512,
            "Pack.Show.S02E01.1080p.BluRay.x264-GRP.mkv": _SIZE,
            "Featurette.mkv": _SIZE,
        },
    )

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert imported.message == (
        "import complete; Pack.Show.S02E01.1080p.BluRay.x264-GRP.mkv: unable to match the "
        "file to this release; Featurette.mkv: unable to match the file to this release"
    )
    assert sorted(_paths(pipeline)) == list(_KEYS)
    placed = sorted(_season(pipeline).iterdir())
    assert len(placed) == 10
    assert all(path.stat().st_size == _SIZE for path in placed)


def test_two_files_of_one_episode_import_the_larger_and_reject_the_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path)
    record = _grab(pipeline)
    small = "Pack.Show.S01E01.720p.HDTV.x264-GRP.mkv"
    _complete(pipeline, monkeypatch, {small: _SIZE // 2} | _episodes(*range(1, 11)))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.message == f"import complete; {small}: already imported from another file"
    assert Path(_paths(pipeline)["s01e01"]).stat().st_size == _SIZE


def test_a_multi_episode_file_in_a_pack_is_the_file_of_both_its_episodes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, events = _pipeline(tmp_path)
    record = _grab(pipeline)
    _complete(
        pipeline,
        monkeypatch,
        {"Pack.Show.S01E01E02.1080p.BluRay.x264-GRP.mkv": _SIZE} | _episodes(*range(3, 11)),
    )

    imported = pipeline.imports.import_completed(record.id)

    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    shared = str(_season(pipeline) / "Pack Show - S01E01E02.mkv")
    paths = _paths(pipeline)
    assert paths["s01e01"] == paths["s01e02"] == shared
    assert paths["s01e03"] == str(_season(pipeline) / "Pack Show - S01E03.mkv")
    assert events[0].record.item_keys == ("s01e01", "s01e02")
    assert len(events) == 9


def test_a_file_within_a_pack_that_is_no_upgrade_is_refused_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removed, seams = _removals()
    pipeline, _events = _pipeline(tmp_path, seams=seams)
    # The better file arrived after the grab; a worse one is replaced.
    record = _grab(pipeline)
    better = tmp_path / "old" / "e03 remux.mkv"
    worse = tmp_path / "old" / "e04 hdtv.mkv"
    better.parent.mkdir()
    better.write_bytes(b"e03 remux")
    worse.write_bytes(b"e04 hdtv")
    pipeline.files.record(ItemFile(None, SHOW, "s01e03", str(better), "bluray-2160p"))
    pipeline.files.record(ItemFile(None, SHOW, "s01e04", str(worse), "hdtv-720p"))
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert imported.message == (
        "import complete; one or more items expected in this release were not imported "
        "or missing from the release: S01E03; Pack.Show.S01E03.1080p.BluRay.x264-GRP.mkv: "
        "not an upgrade for the existing file: existing quality Bluray-2160p, "
        "new quality Bluray-1080p"
    )
    paths = _paths(pipeline)
    assert paths["s01e03"] == str(better) and better.read_bytes() == b"e03 remux"
    assert paths["s01e04"] == str(_season(pipeline) / "Pack Show - S01E04.mkv")
    # Only the replaced episode's old file is superseded.
    assert removed == [str(worse)]
    assert not (_season(pipeline) / "Pack Show - S01E03.mkv").exists()


def test_a_pack_whose_every_matching_file_is_no_upgrade_is_refused_for_good(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    blocked: list[object] = []
    pipeline, _events = _pipeline(tmp_path, seams=Seams(block_release=blocked.append))
    record = _grab(pipeline)
    for key in ("s01e01", "s01e02"):
        pipeline.files.record(ItemFile(None, SHOW, key, f"/tv/{key}.mkv", "bluray-2160p"))
    _complete(pipeline, monkeypatch, _episodes(1, 2))

    failed = pipeline.imports.import_completed(record.id)

    assert failed.state is AcquisitionState.FAILED
    assert failed.message == (
        "Pack.Show.S01E01.1080p.BluRay.x264-GRP.mkv: not an upgrade for the existing file: "
        "existing quality Bluray-2160p, new quality Bluray-1080p; "
        "Pack.Show.S01E02.1080p.BluRay.x264-GRP.mkv: not an upgrade for the existing file: "
        "existing quality Bluray-2160p, new quality Bluray-1080p; release blocklisted"
    )
    assert len(blocked) == 1
    assert _paths(pipeline) == {"s01e01": "/tv/s01e01.mkv", "s01e02": "/tv/s01e02.mkv"}


def test_a_pack_with_no_file_the_release_names_is_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    blocked: list[object] = []
    pipeline, _events = _pipeline(tmp_path, seams=Seams(block_release=blocked.append))
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, {"Featurette.mkv": _SIZE, "Interview.mkv": _SIZE})

    failed = pipeline.imports.import_completed(record.id)

    assert failed.state is AcquisitionState.FAILED
    assert len(blocked) == 1
    assert failed.message == (
        "completed transfer has no file this release's items could import from: "
        "Featurette.mkv: unable to match the file to this release; "
        "Interview.mkv: unable to match the file to this release; release blocklisted"
    )
    assert _paths(pipeline) == {}


def test_a_pack_whose_episodes_the_host_cannot_see_yet_is_retried_not_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A client still moving a finished transfer shows its files one at a time."""

    blocked: list[object] = []
    pipeline, _events = _pipeline(tmp_path, seams=Seams(block_release=blocked.append))
    record = _grab(pipeline)
    extras = {"Featurette.mkv": _SIZE, "Interview.mkv": _SIZE}
    files = _complete(pipeline, monkeypatch, extras | _episodes(*range(1, 11)))
    episodes = [path for path in files if path.name not in extras]
    for path in episodes:
        path.unlink()

    held = pipeline.imports.import_completed(record.id)

    assert held.state is AcquisitionState.GRABBED
    assert episodes[0].name in held.message
    assert blocked == []

    for path in episodes:
        path.write_bytes(b"episode")
    assert pipeline.imports.import_completed(record.id).state is AcquisitionState.IMPORTED
    assert set(_paths(pipeline)) == set(_KEYS)


def test_a_pack_names_the_links_it_did_not_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path)
    record = _grab(pipeline)
    files = _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))
    files[9].unlink()
    files[9].symlink_to(tmp_path / "missing.mkv")

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert "missing from the release: S01E10" in imported.message
    assert f"links are never followed, so not imported: {files[9].name}" in imported.message
    assert sorted(_paths(pipeline)) == sorted(_KEYS[:9])


@pytest.mark.parametrize("link", [f"{_EPISODE}.mkv", "Season 1"])
@pytest.mark.parametrize("missing", [True, False])
@pytest.mark.parametrize("beside", [{}, {"info.nfo": 1}])
def test_a_transfer_with_nothing_but_a_link_to_import_is_held_not_blocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    link: str,
    missing: bool,
    beside: dict[str, int],
) -> None:
    blocked: list[object] = []
    pipeline, _events = _pipeline(tmp_path, _EPISODE, seams=Seams(block_release=blocked.append))
    record = _grab(pipeline, ("s01e05",))
    files = _complete(pipeline, monkeypatch, {**beside, link: _SIZE})
    target = tmp_path / "elsewhere"
    if not missing:
        target.mkdir()
    files[-1].unlink()
    files[-1].symlink_to(target)

    held = pipeline.imports.import_completed(record.id)

    assert held.state is AcquisitionState.GRABBED
    assert held.import_failures == (
        ImportFailure(link, f"{link} is a link, which is never followed"),
    )
    assert blocked == []


def test_a_single_episode_transfer_imports_its_largest_video_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, events = _pipeline(tmp_path, _EPISODE)
    record = _grab(pipeline, ("s01e05",))
    assert record.item_keys == ("s01e05",)
    # Two videos for one episode: the largest is the episode, whatever it is named.
    _complete(pipeline, monkeypatch, {"a.mkv": _SIZE, "b.mkv": _SIZE * 2})

    imported = pipeline.imports.import_completed(record.id)

    destination = _season(pipeline) / "Pack Show - S01E05.mkv"
    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    assert imported.files == (str(destination),)
    assert destination.stat().st_size == _SIZE * 2
    assert [event.record.item_keys for event in events] == [("s01e05",)]


def test_a_file_named_for_every_requested_item_is_their_file_beside_an_extra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only a folder reading of the whole release is blanked, never the file's own name."""

    pipeline, events = _pipeline(tmp_path, "Pack.Show.S01E01E02.1080p.BluRay.x264-GRP")
    record = _grab(pipeline, ("s01e01", "s01e02"))
    _complete(
        pipeline,
        monkeypatch,
        {"Pack.Show.S01E01E02.1080p.BluRay.x264-GRP.mkv": _SIZE, "Behind.The.Scenes.mkv": _SIZE},
    )

    imported = pipeline.imports.import_completed(record.id)

    shared = str(_season(pipeline) / "Pack Show - S01E01E02.mkv")
    assert imported.state is AcquisitionState.IMPORTED
    assert imported.message == (
        "import complete; Behind.The.Scenes.mkv: unable to match the file to this release"
    )
    assert _paths(pipeline) == {"s01e01": shared, "s01e02": shared}
    assert [event.record.item_keys for event in events] == [("s01e01", "s01e02")]


def test_a_file_that_cannot_be_placed_keeps_the_acquisition_grabbed_and_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A disk or permission failure is no verdict on the release: its items stay live."""

    pipeline, events = _pipeline(tmp_path)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))
    place = solarr.acquisition_import._place
    third = "Pack.Show.S01E03.1080p.BluRay.x264-GRP.mkv"

    def failing(source: Path, destination: Path) -> None:
        if source.name == third:
            raise OSError(28, "No space left on device")
        place(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(solarr.acquisition_import, "_place", failing)
        retrying = pipeline.imports.import_completed(record.id)

    assert retrying.state is AcquisitionState.GRABBED
    assert retrying.message == (
        f"import incomplete, retrying: {third}: [Errno 28] No space left on device; "
        "one or more items expected in this release were not imported or missing "
        "from the release: S01E03"
    )
    assert sorted(_paths(pipeline)) == [key for key in _KEYS if key != "s01e03"]
    assert pipeline.service.live() == (retrying,)
    # The partial import is typed, not only told in the message.
    failure = ImportFailure(third, "[Errno 28] No space left on device")
    assert pipeline.acquisitions.get(record.id)[0].import_failures == (failure,)

    imported = pipeline.imports.import_completed(record.id)

    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    assert pipeline.acquisitions.get(record.id)[0].import_failures == ()
    assert sorted(_paths(pipeline)) == list(_KEYS)
    # The retry announces only the file it newly placed.
    assert [event.record.item_keys for event in events[9:]] == [("s01e03",)]
    assert len(events) == 10


def test_a_destination_an_unfinished_import_holds_fails_only_its_own_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))
    held = _season(pipeline) / "Pack Show - S01E05.mkv"
    journal = ImportJournalStore(create_library_engine(tmp_path / "library.db"))
    entry = journal.create(
        LibraryTarget("movie", "other"),
        ("other",),
        "another download",
        str(pipeline.library_root),
        (JournalPart(str(tmp_path / "other"), f"{held}.staged", str(held), "primary", 0),),
        (),
    )

    waiting = pipeline.imports.import_completed(record.id)

    assert waiting.state is AcquisitionState.GRABBED
    (failure,) = waiting.import_failures
    assert failure.reason.startswith("an earlier import of these files is unfinished")
    # The others are placed and recorded, the ones after it too.
    assert sorted(_paths(pipeline)) == sorted(set(_KEYS) - {"s01e05"})
    assert not held.exists()

    journal.advance(entry.id, "rolled_back")

    assert pipeline.imports.import_completed(record.id).state is AcquisitionState.IMPORTED
    assert sorted(_paths(pipeline)) == list(_KEYS)


def test_an_import_that_keeps_failing_is_logged_once_and_named_after_an_hour(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A permission error or a foreign file does not clear by retrying."""

    now = [5000.0]
    monkeypatch.setattr(solarr.acquisition_import, "monotonic", lambda: now[0])
    pipeline, _events = _pipeline(tmp_path)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))
    place = solarr.acquisition_import._place
    third = "Pack.Show.S01E03.1080p.BluRay.x264-GRP.mkv"

    def refusing(source: Path, destination: Path) -> None:
        if source.name == third:
            raise PermissionError(13, "Permission denied")
        place(source, destination)

    reason = f"{third}: [Errno 13] Permission denied"
    with monkeypatch.context() as patch, caplog.at_level(logging.WARNING):
        patch.setattr(solarr.acquisition_import, "_place", refusing)
        pipeline.imports.import_completed(record.id)
        now[0] += STUCK_IMPORT_AFTER - 1
        pipeline.imports.import_completed(record.id)
        assert pipeline.imports.stuck_imports() == ()
        now[0] += 1
        assert pipeline.imports.stuck_imports() == ((record.id, reason),)

    logged = [entry.getMessage() for entry in caplog.records if record.id in entry.getMessage()]
    assert logged == [
        f"import of acquisition {record.id} did not place every file and will retry: {reason}"
    ]
    imported = pipeline.imports.import_completed(record.id)
    assert imported.state is AcquisitionState.IMPORTED
    assert pipeline.imports.stuck_imports() == ()


def test_a_file_naming_an_episode_the_grab_did_not_cover_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, events = _pipeline(tmp_path, "Pack.Show.S01E01E02.1080p.BluRay.x264-GRP")
    record = _grab(pipeline, ("s01e01", "s01e02"))
    assert record.item_keys == ("s01e01", "s01e02")
    _complete(pipeline, monkeypatch, _episodes(1, 2, 3))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert imported.message == (
        "import complete; Pack.Show.S01E03.1080p.BluRay.x264-GRP.mkv: S01E03 was not found "
        "in the grabbed release"
    )
    assert sorted(_paths(pipeline)) == ["s01e01", "s01e02"]
    assert [event.record.item_keys for event in events] == [("s01e01",), ("s01e02",)]


def test_a_multi_episode_release_of_one_video_is_still_one_shared_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, events = _pipeline(tmp_path, "Pack.Show.S01E01E02.1080p.BluRay.x264-GRP")
    record = _grab(pipeline, ("s01e01", "s01e02"))
    _complete(pipeline, monkeypatch, {"show.mkv": _SIZE, "show.nfo": 10})

    imported = pipeline.imports.import_completed(record.id)

    shared = str(_season(pipeline) / "Pack Show - S01E01E02.mkv")
    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    assert _paths(pipeline) == {"s01e01": shared, "s01e02": shared}
    assert [event.record.item_keys for event in events] == [("s01e01", "s01e02")]


def test_a_pack_video_named_as_a_whole_season_is_refused_and_supersedes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Upstream's ``FullSeasonSpecification``: a video whose own name reads as a
    whole season is no episode's file, so it replaces none."""

    removed, seams = _removals()
    pipeline, _events = _pipeline(tmp_path, seams=seams)
    record = _grab(pipeline)
    present = tmp_path / "old" / "e10.mkv"
    present.parent.mkdir()
    present.write_bytes(b"e10")
    pipeline.files.record(ItemFile(None, SHOW, "s01e10", str(present), "hdtv-720p"))
    _complete(pipeline, monkeypatch, {**_episodes(*range(1, 10)), f"{_PACK}.mkv": _SIZE * 2})

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert imported.message == (
        "import complete; one or more items expected in this release were not imported "
        f"or missing from the release: S01E10; {_PACK}.mkv: single episode file contains "
        "all episodes in seasons; review the file name or import it manually"
    )
    paths = _paths(pipeline)
    assert paths["s01e10"] == str(present) and present.read_bytes() == b"e10"
    assert paths["s01e09"] == str(_season(pipeline) / "Pack Show - S01E09.mkv")
    assert removed == []


_ANIME = LibraryTarget("tv", "jujutsu-kaisen")
_ANIME_PACK = "[Almighty] Jujutsu Kaisen S3 [BD 1920x1080 x264 FLAC][Multiple subs]"
_ANIME_KEYS = tuple(f"s03e{number:02d}" for number in range(1, 13))


def test_an_anime_pack_of_season_dash_episode_files_imports_each_as_its_episode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A deployed layout: ``Season 3/[Almighty] … S3 - NN […].mkv``.

    Each name read as a season range (``S3 - 01`` as seasons 3 and 1, ``S3 - 03``
    as season 3), so episode 3 became the whole season's file and replaced the
    twelve present files. Under the series' context each is season 3's episode.
    """

    database = tmp_path / "library.db"
    migrate(database)
    seeding = LibraryStore(engine=create_library_engine(database))
    seeding.add_tv(
        TvRecord(
            _ANIME,
            "Jujutsu Kaisen",
            (),
            (
                *(
                    EpisodeRecord(MediaItem(_ANIME, f"s01e{number:02d}"), 1, number, (number,))
                    for number in range(1, 4)
                ),
                *(
                    EpisodeRecord(MediaItem(_ANIME, key), 3, number, (47 + number,))
                    for number, key in enumerate(_ANIME_KEYS, start=1)
                ),
            ),
        )
    )
    seeding.close()
    removed, seams = _removals()
    pipeline = _build_pipeline(tmp_path, catalog=f"titles:{_ANIME_PACK}", seed=False, seams=seams)
    record = pipeline.service.start(_ANIME, _ANIME_KEYS)
    assert record.state is AcquisitionState.GRABBED, record.rejections
    assert record.item_keys == _ANIME_KEYS
    previous = tmp_path / "old"
    previous.mkdir()
    for key in _ANIME_KEYS:
        path = previous / f"{key}.mkv"
        path.write_bytes(key.encode())
        pipeline.files.record(ItemFile(None, _ANIME, key, str(path), "hdtv-720p"))
    names = {
        f"[Almighty] Jujutsu Kaisen S3 - {number:02d} [BD 1920x1080 x264 FLAC].mkv": _SIZE
        for number in range(1, 13)
    }
    sources = _complete(
        pipeline, monkeypatch, {**names, "Extras/NCOP.mkv": _SIZE}, folder="Season 3"
    )

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert imported.message == "import complete; NCOP.mkv: unable to match the file to this release"
    season = pipeline.library_root / "Jujutsu Kaisen" / "Season 03"
    present = {key: pipeline.files.get(_ANIME, key) for key in _ANIME_KEYS}
    assert {key: item.path for key, item in present.items() if item is not None} == {
        key: str(season / f"Jujutsu Kaisen - S03E{number:02d}.mkv")
        for number, key in enumerate(_ANIME_KEYS, start=1)
    }
    for source, key in zip(sources[:12], _ANIME_KEYS, strict=True):
        assert Path(str(season / f"Jujutsu Kaisen - S03E{key[-2:]}.mkv")).samefile(source)
    assert sorted(removed) == sorted(str(previous / f"{key}.mkv") for key in _ANIME_KEYS)


def test_a_single_full_season_named_video_supersedes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removed, seams = _removals()
    pipeline, events = _pipeline(tmp_path, seams=seams)
    record = _grab(pipeline)
    present = tmp_path / "old.mkv"
    present.write_bytes(b"old episode")
    pipeline.files.record(ItemFile(None, SHOW, "s01e01", str(present), "hdtv-720p"))
    _complete(pipeline, monkeypatch, {f"{_PACK}.mkv": _SIZE})

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.FAILED
    assert "single episode file contains all episodes in seasons" in imported.message
    assert _paths(pipeline) == {"s01e01": str(present)}
    assert present.read_bytes() == b"old episode"
    assert removed == []
    assert events == []


@pytest.mark.parametrize(
    ("release", "names", "keys"),
    [
        ("Show.Curse.S01.1080p.WEB-DL.x264-GRP", ("S01E01.mkv", "S01E02.mkv"), (1, 2)),
        (
            "Show.Curse.S01.1080p.WEB-DL.x264-GRP",
            ("Show.Curse.S01E01.1080p.WEB-DL.mkv", "Show.Curse.S01E02.1080p.WEB-DL.mkv"),
            (1, 2),
        ),
        ("Show.Curse.S01E01.1080p.WEB-DL.x264-GRP", ("S01E01.mkv",), (1,)),
    ],
)
@pytest.mark.parametrize(
    "aliases",
    [
        (TitleAlias("Show Curse", season=2, scene_season=1),),
        # Beside an entry for another season, the file takes the release's.
        (TitleAlias("Show Curse", 1, 2), TitleAlias("Show Curse", 2, 1)),
    ],
)
def test_an_untitled_file_counts_seasons_as_its_release_does(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    release: str,
    names: tuple[str, ...],
    keys: tuple[int, ...],
    aliases: tuple[TitleAlias, ...],
) -> None:
    """``Show Curse`` season 1 is season 2, in its files' bare names too."""

    database = tmp_path / "library.db"
    migrate(database)
    seeding = LibraryStore(engine=create_library_engine(database))
    seeding.add_tv(
        TvRecord(
            SHOW,
            "Pack Show",
            aliases,
            tuple(
                EpisodeRecord(
                    MediaItem(SHOW, f"s{season:02d}e{number:02d}"),
                    season,
                    number,
                    air_date=date(2020, season, number),
                )
                for season in (1, 2)
                for number in (1, 2)
            ),
        )
    )
    seeding.close()
    pipeline = _build_pipeline(tmp_path, catalog=f"titles:{release}", seed=False)
    record = _grab(pipeline, tuple(f"s02e{number:02d}" for number in keys))
    # The client's folder need not repeat the release's name.
    _complete(pipeline, monkeypatch, dict.fromkeys(names, _SIZE), folder="job-1")

    finished = pipeline.imports.import_completed(record.id)

    assert finished.state is AcquisitionState.IMPORTED, finished.message
    show = pipeline.library_root / "Pack Show"
    assert len(list((show / "Season 02").glob("*.mkv"))) == len(keys)
    assert not (show / "Season 01").exists()


_ALIASED = LibraryTarget("tv", "anime-show")


def _anime_grab(tmp_path: Path, release: str) -> tuple[Pipeline, AcquisitionRecord]:
    """An absolute-numbered series, two seasons of twelve, whose second season's
    title is an alias of the whole series, grabbed as S02E11."""

    database = tmp_path / "library.db"
    migrate(database)
    seeding = LibraryStore(engine=create_library_engine(database))
    seeding.add_tv(
        TvRecord(
            _ALIASED,
            "Anime Show",
            (
                TitleAlias("Anime Show 1st Season"),
                TitleAlias("Anime Show 2nd Season"),
                TitleAlias("Anime Show S2"),
                TitleAlias("First Arc", season=1),
            ),
            tuple(
                EpisodeRecord(
                    MediaItem(_ALIASED, f"s{season:02d}e{number:02d}"),
                    season,
                    number,
                    absolute_numbers=((season - 1) * 12 + number,),
                )
                for season in (1, 2)
                for number in range(1, 13)
            ),
            preferred_shape=InterpretationShape.ABSOLUTE_EPISODE,
        )
    )
    seeding.close()
    pipeline = _build_pipeline(tmp_path, catalog=f"titles:{release}", seed=False)
    record = pipeline.service.start(_ALIASED, ("s02e11",))
    assert record.state is AcquisitionState.GRABBED, record.rejections
    return pipeline, record


@pytest.mark.parametrize(
    "name",
    [
        "[Group] Anime Show 2nd Season - 11 [1080p].mkv",
        "[Group] Anime Show S2 - 11 [1080p].mkv",
        # The same episode's true absolute number.
        "[Group] Anime Show - 23 [1080p].mkv",
    ],
)
def test_the_only_file_of_a_grab_may_number_its_episode_absolutely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    release = "[Group] Anime Show S02E11 [1080p][WEB-DL]"
    pipeline, record = _anime_grab(tmp_path, release)
    _complete(pipeline, monkeypatch, {name: _SIZE}, release)

    imported = pipeline.imports.import_completed(record.id)

    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    assert [
        number
        for number in ("s01e11", "s02e11")
        if pipeline.files.get(_ALIASED, number) is not None
    ] == ["s02e11"]


@pytest.mark.parametrize(
    "names",
    [
        # Another episode's number: the file is not the one grabbed.
        {"[Group] Anime Show - 05 [1080p].mkv": _SIZE},
        # Absolute 11 is the first season's, in an absolute-numbered series.
        {"[Group] Anime Show - 11 [1080p].mkv": _SIZE},
        # A season the title names or stands for says which episode it is.
        {"[Group] Anime Show 1st Season - 11 [1080p].mkv": _SIZE},
        {"[Group] First Arc - 11 [1080p].mkv": _SIZE},
        {"[Group] Anime Show S01E11 [1080p].mkv": _SIZE},
        # Several videos: nothing says which of them the release's name means.
        {"[Group] Anime Show S2 - 11 [1080p].mkv": _SIZE, "[Group] Anime Show S2 - 10.mkv": 10},
    ],
)
def test_a_file_that_is_not_plainly_the_grabbed_episode_is_not_imported_as_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, names: dict[str, int]
) -> None:
    release = "[Group] Anime Show S02E11 [1080p][WEB-DL]"
    pipeline, record = _anime_grab(tmp_path, release)
    _complete(pipeline, monkeypatch, names, release)

    failed = pipeline.imports.import_completed(record.id)

    assert failed.state is AcquisitionState.FAILED
    assert "was not found in the grabbed release" in failed.message
    assert pipeline.files.list(_ALIASED) == ()
