"""How a finished transfer's files group into import units (ADR-0091).

The video modules make one one-file unit per video. Nothing ships a unit of
several files yet, so a synthetic classifier stands in for it here.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path, PurePosixPath

import pytest

from solarr.media import (
    ContentClassifier,
    FileFacts,
    ImportLayout,
    ImportUnit,
    MediaItem,
    TvModule,
    UnitCompleteness,
    UnitPart,
    classifier_for,
)
from solarr.media_info import MediaFacts, UnreadableVideo
from solarr.queue import AcquisitionState, ImportFailure

from .test_acquisition import Seams
from .test_pack_import import (
    _EPISODE,
    _PACK,
    SHOW,
    _complete,
    _episodes,
    _grab,
    _paths,
    _pipeline,
    _season,
)

_FACTS = MediaFacts("matroska", 1.0, None)


def _video(path: Path, size: int) -> str:
    with path.open("wb") as handle:
        handle.truncate(size)
    return str(path)


def test_video_classifier_selects_largest_video_for_single_item_movie_with_featurette(
    tmp_path: Path,
) -> None:
    files = [
        _video(tmp_path / "Making.Of.mkv", 100),
        _video(tmp_path / "Movie.2020.mkv", 5000),
        _video(tmp_path / "Deleted.Scene.mkv", 200),
    ]

    units = classifier_for(None).classify_transfer(files, requested_items=1)

    assert units == (ImportUnit((UnitPart(tmp_path / "Movie.2020.mkv", "primary"),)),)
    assert units[0].completeness is UnitCompleteness.COMPLETE


def test_video_classifier_yields_independent_units_for_multi_item_season_pack(
    tmp_path: Path,
) -> None:
    files = [_video(tmp_path / f"Show.S01E0{number}.mkv", number) for number in (1, 2, 3)]
    files.append(_video(tmp_path / "Show.S01E01.sample.mkv", 1))

    units = classifier_for(None).classify_transfer(files, requested_items=3)

    assert [[part.source for part in unit.parts] for unit in units] == [
        [Path(name)] for name in files[:3]
    ]


def test_a_module_without_the_facet_gets_the_video_behaviour_around_its_own_names() -> None:
    class Plain:
        def import_layout(
            self, items: tuple[MediaItem, ...], file: FileFacts | None = None
        ) -> PurePosixPath:
            return PurePosixPath("Title/Season 01/Name")

    classifier = classifier_for(Plain())

    assert isinstance(classifier, ContentClassifier)
    assert classifier.valid_probe(None) is None
    assert classifier.valid_probe(_FACTS) is None
    assert classifier.unit_layout((), ImportUnit(())) == ImportLayout(
        PurePosixPath("Title"), (PurePosixPath("Season 01/Name"),)
    )


def test_multi_segment_target_folder_never_doubles_recorded_target_path_and_rejects_traversal(
    tmp_path: Path,
) -> None:
    pipeline, _events = _pipeline(tmp_path)
    layout = PurePosixPath("Author/Series/Book/CD1/Track")

    def place(path: PurePosixPath, depth: int) -> Path:
        return pipeline.imports.import_destination(SHOW, path, ".mp3", folder_depth=depth)

    # No recorded path: every segment goes below the library root.
    assert place(layout, 3) == pipeline.library_root / "Author/Series/Book/CD1/Track.mp3"
    pipeline.imports._path_for = lambda _target: str(tmp_path / "Author/Series/Book")
    assert place(layout, 3) == tmp_path / "Author/Series/Book/CD1/Track.mp3"

    for unsafe, depth in (
        (PurePosixPath("/etc/passwd"), 1),
        (PurePosixPath("Title/../../escape"), 1),
        (PurePosixPath("Title/CD1/.."), 1),
        (PurePosixPath("Author/Series/Book"), 3),  # names no file below the folder
        (PurePosixPath("Title"), 1),
        (PurePosixPath(), 1),
        (PurePosixPath("Title/Name"), 0),
    ):
        for recorded in (str(tmp_path / "recorded"), None):
            pipeline.imports._path_for = lambda _target, path=recorded: path
            with pytest.raises(ValueError, match="does not name a file inside"):
                place(unsafe, depth)


def _book(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the TV module group a transfer's ``.mp3`` files into one unit."""

    def classify(
        _module: TvModule, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]:
        sources = sorted(Path(name) for name in files)
        parts = tuple(UnitPart(source, "primary", index) for index, source in enumerate(sources))
        seen = all(source.exists() for source in sources)
        completeness = UnitCompleteness.COMPLETE if seen else UnitCompleteness.INCOMPLETE
        return (ImportUnit(parts, completeness, "" if seen else "some chapters are missing"),)

    def layout(
        _module: TvModule,
        _items: tuple[MediaItem, ...],
        unit: ImportUnit,
        _file: FileFacts | None = None,
    ) -> ImportLayout:
        return ImportLayout(
            PurePosixPath("Author/Book"),
            tuple(PurePosixPath(f"Chapter {part.position + 1:02d}") for part in unit.parts),
        )

    monkeypatch.setattr(TvModule, "classify_transfer", classify)
    monkeypatch.setattr(TvModule, "unit_layout", layout)


def _chapters() -> dict[str, int]:
    return {f"{number:02d}.mp3": 10 for number in range(1, 41)}


def test_synthetic_multi_part_classifier_names_40_parts_uniquely_and_flags_unseen_as_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, events = _pipeline(tmp_path, title=_EPISODE)
    _book(monkeypatch)
    record = _grab(pipeline, ("s01e05",))
    sources = _complete(pipeline, monkeypatch, _chapters())
    module = pipeline.modules["tv"]
    classifier = classifier_for(module)
    (unit,) = classifier.classify_transfer([str(path) for path in sources], requested_items=1)
    layout = classifier.unit_layout((), unit)
    names = {
        pipeline.imports.import_destination(
            SHOW,
            layout.target_folder / relative,
            part.source.suffix,
            folder_depth=len(layout.target_folder.parts),
        )
        for part, relative in zip(unit.parts, layout.relative_files, strict=True)
    }
    assert len(names) == 40

    held = pipeline.imports.import_completed(record.id)

    reason = "01.mp3: an item of 40 files cannot be imported yet"
    assert held.state is AcquisitionState.GRABBED
    assert held.import_failures == (ImportFailure("01.mp3", reason),)
    assert held.message == f"not imported yet, retrying: {reason}"
    assert not pipeline.library_root.exists() or not any(pipeline.library_root.rglob("*.mp3"))
    assert _paths(pipeline) == {} and events == []

    sources[6].unlink()
    assert classifier.classify_transfer([str(path) for path in sources], requested_items=1)[
        0
    ].completeness is (UnitCompleteness.INCOMPLETE)
    held = pipeline.imports.import_completed(record.id)

    assert held.state is AcquisitionState.GRABBED
    assert held.import_failures == (
        ImportFailure("01.mp3", "01.mp3: some chapters are missing", unseen=True),
    )
    assert _paths(pipeline) == {}


@pytest.mark.parametrize(
    "completeness",
    [UnitCompleteness.INCOMPLETE, UnitCompleteness.AMBIGUOUS, UnitCompleteness.INVALID],
)
def test_a_one_file_unit_that_is_not_complete_is_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, completeness: UnitCompleteness
) -> None:
    pipeline, _events = _pipeline(tmp_path, title=_EPISODE)
    record = _grab(pipeline, ("s01e05",))
    (source,) = _complete(pipeline, monkeypatch, _episodes(5))
    monkeypatch.setattr(
        TvModule,
        "classify_transfer",
        lambda _module, _files, *, requested_items: (
            ImportUnit((UnitPart(source, "primary"),), completeness),
        ),
    )

    held = pipeline.imports.import_completed(record.id)

    assert held.state is AcquisitionState.GRABBED
    assert held.message == (
        f"not imported yet, retrying: {source.name}: the files are {completeness.value}"
    )
    assert _paths(pipeline) == {}


def test_a_transfer_the_classifier_finds_no_unit_in_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, _events = _pipeline(tmp_path, title=_EPISODE)
    record = _grab(pipeline, ("s01e05",))
    _complete(pipeline, monkeypatch, _episodes(5))
    monkeypatch.setattr(
        TvModule, "classify_transfer", lambda _module, _files, *, requested_items: ()
    )

    failed = pipeline.imports.import_completed(record.id)

    assert failed.state is AcquisitionState.FAILED
    assert failed.message.startswith("completed transfer contains no file to import")


@pytest.mark.parametrize("numbers", [(5,), (5, 6)])
def test_an_import_is_filed_by_the_classifiers_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, numbers: tuple[int, ...]
) -> None:
    pipeline, _events = _pipeline(tmp_path, title=_EPISODE if len(numbers) == 1 else _PACK)
    keys = tuple(f"s01e{number:02d}" for number in numbers)
    record = _grab(pipeline, keys)
    _complete(pipeline, monkeypatch, _episodes(*numbers))

    def layout(
        _module: TvModule,
        items: tuple[MediaItem, ...],
        _unit: ImportUnit,
        _file: FileFacts | None = None,
    ) -> ImportLayout:
        return ImportLayout(PurePosixPath("A/B"), (PurePosixPath("Disc", items[0].key),))

    monkeypatch.setattr(TvModule, "unit_layout", layout)
    pipeline.imports._path_for = lambda _target: str(tmp_path / "A/B")

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED, imported.message
    assert _paths(pipeline) == {key: str(tmp_path / "A/B/Disc" / f"{key}.mkv") for key in keys}


@pytest.mark.parametrize("numbers", [(5,), (5, 6)])
def test_a_probe_the_classifier_refuses_is_not_imported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, numbers: tuple[int, ...]
) -> None:
    seams = Seams(read_source=lambda _path: _FACTS, file_clock=lambda: 4e9)
    title = _EPISODE if len(numbers) == 1 else _PACK
    pipeline, _events = _pipeline(tmp_path, title=title, seams=seams)
    record = _grab(pipeline, tuple(f"s01e{number:02d}" for number in numbers))
    sources = _complete(pipeline, monkeypatch, _episodes(*numbers))
    monkeypatch.setattr(
        TvModule,
        "valid_probe",
        lambda _module, facts: "no audio in it" if facts == _FACTS else None,
    )

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.FAILED
    assert f"{sources[0].name}: no audio in it" in imported.message
    assert _paths(pipeline) == {}


def test_a_refused_probe_of_a_file_just_written_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seams = Seams(read_source=lambda _path: _FACTS)
    pipeline, _events = _pipeline(tmp_path, title=_EPISODE, seams=seams)
    record = _grab(pipeline, ("s01e05",))
    (source,) = _complete(pipeline, monkeypatch, _episodes(5))
    monkeypatch.setattr(TvModule, "valid_probe", lambda _module, _facts: "no audio in it")

    held = pipeline.imports.import_completed(record.id)

    assert held.state is AcquisitionState.GRABBED
    assert held.import_failures == (
        ImportFailure(source.name, f"{source.name}: no audio in it; it may still be being written"),
    )


def test_a_file_still_settling_does_not_make_the_files_already_read_be_read_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads: list[str] = []

    def read(path: Path) -> MediaFacts:
        reads.append(path.name)
        if "E06" in path.name:
            raise UnreadableVideo("Invalid data found when processing input")
        return _FACTS

    pipeline, _events = _pipeline(tmp_path, seams=Seams(read_source=read))
    record = _grab(pipeline, ("s01e05", "s01e06"))
    first, second = _complete(pipeline, monkeypatch, _episodes(5, 6))

    for _poll in range(2):
        held = pipeline.imports.import_completed(record.id)
        assert held.message.endswith(f"{second.name}: ffprobe finds no video in it yet")

    assert reads == [first.name, second.name, second.name]
    assert not _season(pipeline).exists()


def test_a_unit_without_a_file_is_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pipeline, _events = _pipeline(tmp_path, title=_EPISODE)
    record = _grab(pipeline, ("s01e05",))
    _complete(pipeline, monkeypatch, _episodes(5))
    monkeypatch.setattr(
        TvModule,
        "classify_transfer",
        lambda _module, _files, *, requested_items: (
            ImportUnit((), UnitCompleteness.INVALID, "no chapter list"),
        ),
    )

    held = pipeline.imports.import_completed(record.id)

    assert held.state is AcquisitionState.GRABBED
    assert held.message == f"not imported yet, retrying: {record.query}: no chapter list"
