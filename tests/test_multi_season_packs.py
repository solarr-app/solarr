"""A pack of several seasons is grabbed only by a person and imports each file
as the episodes it names.

Sonarr's v5 prerelease line (``develop`` at v5.0.0.2941, #8938 closed by #9075):
``MultiSeasonSpecification`` still rejects the pack for automatic grabs ("not
grabbed automatically. Grab it from interactive search to import all
seasons"); ``MultiSeasonPackSpecification`` rejects a file of the pack with no
season of its own (``Show.E05.mkv``, a mini-series reading) and an absolute-
numbered file whose number maps out of its ``Season N`` folder. Stable v4,
which the compat surfaces emulate, still refuses the pack outright.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from solarr.files.records import ItemFile
from solarr.media import EpisodeRecord, LibraryTarget, MediaItem, TvRecord
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr_parser import InterpretationShape

from .test_acquisition import Pipeline, _build_pipeline
from .test_pack_import import _complete, _removals

SHOW = LibraryTarget("tv", "multi-show")
_KEYS = ("s01e01", "s01e02", "s02e01", "s02e02")
_PACK = "Multi.Show.S01-S02.1080p.BluRay.x264-GRP"
_SIZE = 4096
_REFUSAL = (
    "a pack of several seasons is not grabbed automatically; "
    "grab it from a manual search to import every season"
)
_NO_SEASON = (
    "unable to determine the season of a file in a pack of several seasons; "
    "review the file name or import it manually"
)


def _pipeline(
    tmp_path: Path, title: str = _PACK, *, anime: bool = False, removals: bool = False
) -> tuple[Pipeline, list[str]]:
    database = tmp_path / "library.db"
    migrate(database)
    seeding = LibraryStore(engine=create_library_engine(database))
    seeding.add_tv(
        TvRecord(
            SHOW,
            "Multi Show",
            (),
            tuple(
                EpisodeRecord(
                    MediaItem(SHOW, key),
                    int(key[1:3]),
                    int(key[4:]),
                    (index,),
                    air_date=date(2020, 1, index),
                )
                for index, key in enumerate(_KEYS, start=1)
            ),
            InterpretationShape.ABSOLUTE_EPISODE if anime else None,
        )
    )
    seeding.close()
    removed, seams = _removals()
    pipeline = _build_pipeline(
        tmp_path, catalog=f"titles:{title}", seed=False, seams=seams if removals else None
    )
    return pipeline, removed


def _grab(pipeline: Pipeline) -> AcquisitionRecord:
    (candidate,) = pipeline.service.candidates(SHOW, _KEYS)
    record = pipeline.service.grab(SHOW, _KEYS, candidate.release, candidate.indexer)
    assert record.state is AcquisitionState.GRABBED, record.message
    return record


def _present(pipeline: Pipeline, tmp_path: Path, key: str) -> Path:
    """A good file already present for ``key``, worse than nothing the pack brings."""

    path = tmp_path / "old" / f"{key} remux.mkv"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(key.encode())
    pipeline.files.record(ItemFile(None, SHOW, key, str(path), "hdtv-720p"))
    return path


def _paths(pipeline: Pipeline) -> dict[str, str]:
    present = (pipeline.files.get(SHOW, key) for key in _KEYS)
    return {item.item_key: item.path for item in present if item is not None}


def _season(pipeline: Pipeline, season: int) -> Path:
    return pipeline.library_root / "Multi Show" / f"Season {season:02d}"


def test_automatic_acquisition_refuses_the_pack_and_says_a_person_may_grab_it(
    tmp_path: Path,
) -> None:
    pipeline, _removed = _pipeline(tmp_path)

    record = pipeline.service.start(SHOW, _KEYS)
    (candidate,) = pipeline.service.candidates(SHOW, _KEYS)

    assert record.state is AcquisitionState.FAILED
    assert [rejection.reason for rejection in record.rejections] == [_REFUSAL]
    assert (candidate.accepted, candidate.reason, candidate.grabbable) == (False, _REFUSAL, True)


def test_the_refusal_names_the_other_seasons_episodes_a_grab_would_also_take(
    tmp_path: Path,
) -> None:
    """A person may grab the pack from a season-one search, and the
    grab takes the season-two episodes too, unmonitored ones included; the
    refusal says so rather than naming only the several seasons."""

    pipeline, _removed = _pipeline(tmp_path)
    pipeline.details.monitor_item(SHOW, "s02e02", monitored=False)

    (candidate,) = pipeline.service.candidates(SHOW, ("s01e01", "s01e02"))

    assert candidate.reason == f"{_REFUSAL}; the release also covers unmonitored S02E02"
    assert candidate.grabbable is True


def test_a_single_video_named_for_two_seasons_is_the_file_of_its_first_episode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``S01E02-S02E01`` reads as S01E02, as upstream's parser reads
    it (a second season goes to the next pattern), so the video is that
    episode's file and records no other."""

    pipeline, removed = _pipeline(tmp_path, removals=True)
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, {"Multi.Show.S01E02-S02E01.1080p.BluRay.x264-GRP.mkv": _SIZE})

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert _paths(pipeline) == {
        "s01e02": str(_season(pipeline, 1) / "Multi Show - S01E02.mkv"),
    }
    assert removed == []


def test_a_manual_grab_of_the_pack_acquires_every_season(tmp_path: Path) -> None:
    pipeline, _removed = _pipeline(tmp_path)
    (candidate,) = pipeline.service.candidates(SHOW, ("s02e01",))
    assert candidate.grabbable

    record = pipeline.service.grab(SHOW, ("s02e01",), candidate.release, candidate.indexer)

    assert record.state is AcquisitionState.GRABBED
    assert record.item_keys == _KEYS


def test_each_file_of_the_pack_imports_as_its_own_season_and_episode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, removed = _pipeline(tmp_path, removals=True)
    record = _grab(pipeline)
    worse = _present(pipeline, tmp_path, "s02e01")
    _complete(
        pipeline,
        monkeypatch,
        {
            f"Season {season}/Multi.Show.S0{season}E0{number}.1080p.BluRay.x264-GRP.mkv": _SIZE
            for season in (1, 2)
            for number in (1, 2)
        },
    )

    imported = pipeline.imports.import_completed(record.id)

    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    assert _paths(pipeline) == {
        key: str(_season(pipeline, int(key[1:3])) / f"Multi Show - S{key[1:3]}E{key[4:]}.mkv")
        for key in _KEYS
    }
    assert removed == [str(worse)]


def test_a_file_with_no_season_of_its_own_replaces_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``Multi.Show.E01`` reads as season 1 (a mini-series reading), and a bare
    ``01.mkv`` only through its ``Season 2`` folder: in a pack of two seasons
    either could be either season's episode, so neither is imported."""

    pipeline, removed = _pipeline(tmp_path, removals=True)
    record = _grab(pipeline)
    good_one = _present(pipeline, tmp_path, "s01e01")
    good_two = _present(pipeline, tmp_path, "s02e02")
    _complete(
        pipeline,
        monkeypatch,
        {
            "Season 2/Multi.Show.E01.1080p.BluRay.x264-GRP.mkv": _SIZE,
            "Season 2/02.mkv": _SIZE,
            "Season 1/Multi.Show.S01E02.1080p.BluRay.x264-GRP.mkv": _SIZE,
        },
    )

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert f"Multi.Show.E01.1080p.BluRay.x264-GRP.mkv: {_NO_SEASON}" in imported.message
    assert f"02.mkv: {_NO_SEASON}" in imported.message
    paths = _paths(pipeline)
    assert paths["s01e01"] == str(good_one) and good_one.read_bytes() == b"s01e01"
    assert paths["s02e02"] == str(good_two) and good_two.read_bytes() == b"s02e02"
    assert paths["s01e02"] == str(_season(pipeline, 1) / "Multi Show - S01E02.mkv")
    assert removed == []


def test_an_absolute_number_outside_its_season_folder_replaces_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pack restarting absolute numbers per season: ``Season 2/… - 01`` is
    absolute 1, season 1's first episode, and must not replace it."""

    pipeline, removed = _pipeline(tmp_path, anime=True, removals=True)
    record = _grab(pipeline)
    good = _present(pipeline, tmp_path, "s01e01")
    _complete(
        pipeline,
        monkeypatch,
        {
            "Season 2/[GRP] Multi Show - 01 [1080p].mkv": _SIZE,
            "Season 2/[GRP] Multi Show - 04 [1080p].mkv": _SIZE,
        },
    )

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert (
        "[GRP] Multi Show - 01 [1080p].mkv: the file is in a folder naming season 2, but "
        "its absolute episode number maps to a different season; import it manually"
    ) in imported.message
    paths = _paths(pipeline)
    assert paths["s01e01"] == str(good) and good.read_bytes() == b"s01e01"
    # Absolute 4 is season 2's second episode: its own folder's season.
    assert paths["s02e02"] == str(_season(pipeline, 2) / "Multi Show - S02E02.mkv")
    assert removed == []


def test_a_single_video_of_the_pack_is_the_file_of_the_episode_it_names_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, removed = _pipeline(tmp_path, removals=True)
    record = _grab(pipeline)
    good = _present(pipeline, tmp_path, "s01e01")
    _complete(pipeline, monkeypatch, {"Multi.Show.S02E01.1080p.BluRay.x264-GRP.mkv": _SIZE})

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    paths = _paths(pipeline)
    assert paths == {
        "s01e01": str(good),
        "s02e01": str(_season(pipeline, 2) / "Multi Show - S02E01.mkv"),
    }
    assert good.read_bytes() == b"s01e01"
    assert removed == []


def test_a_single_video_that_names_no_season_is_refused_and_replaces_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, removed = _pipeline(tmp_path, removals=True)
    record = _grab(pipeline)
    good = _present(pipeline, tmp_path, "s01e01")
    _complete(pipeline, monkeypatch, {"video.mkv": _SIZE})

    imported = pipeline.imports.import_completed(record.id)

    # A person chose the release: the import fails with the reason and the
    # release is not blocked for them.
    assert (imported.state, imported.message) == (
        AcquisitionState.FAILED,
        f"video.mkv: {_NO_SEASON}",
    )
    assert _paths(pipeline) == {"s01e01": str(good)}
    assert good.read_bytes() == b"s01e01"
    assert removed == []


@pytest.mark.parametrize(
    "folder",
    [
        "Multi Show 2nd Season",
        "Staffel 2",
        "Multi Show Season 2 Part 1",
        "Multi Show - S02 - 1080p",
    ],
)
def test_an_absolute_file_under_any_season_two_folder_never_replaces_season_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str
) -> None:
    """A pack that restarts its numbering per season: ``- 01`` under a
    season-2 folder is not the series' first episode, however the folder
    spells its season."""
    pipeline, removed = _pipeline(tmp_path, anime=True, removals=True)
    record = _grab(pipeline)
    good = _present(pipeline, tmp_path, "s01e01")
    _complete(
        pipeline,
        monkeypatch,
        {
            f"{folder}/[GRP] Multi Show - 01 [1080p].mkv": 4096,
            f"{folder}/[GRP] Multi Show - 02 [1080p].mkv": 4096,
        },
    )

    pipeline.imports.import_completed(record.id)

    assert _paths(pipeline)["s01e01"] == str(good)
    assert removed == []


def test_a_single_video_named_for_another_episode_is_not_the_grabbed_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    title = "Multi.Show.S01E01.1080p.BluRay.x264-GRP"
    pipeline, removed = _pipeline(tmp_path, title, removals=True)
    (candidate,) = pipeline.service.candidates(SHOW, ("s01e01",))
    record = pipeline.service.grab(SHOW, ("s01e01",), candidate.release, candidate.indexer)
    good = _present(pipeline, tmp_path, "s01e02")
    _complete(
        pipeline,
        monkeypatch,
        {"Multi.Show.S01E02.1080p.BluRay.x264-GRP.mkv": 4096},
        folder=title,
    )

    pipeline.imports.import_completed(record.id)

    assert _paths(pipeline)["s01e02"] == str(good)
    assert "s01e01" not in _paths(pipeline)
    assert removed == []
