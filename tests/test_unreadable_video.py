"""An import refuses a file ffprobe finds no video in, and only that (ADR-0070)."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from solarr.files.records import ItemFile
from solarr.imports.placement import UNREADABLE_SETTLE
from solarr.media.info import MediaFacts, UnreadableVideo
from solarr.queue import AcquisitionState

from .test_acquisition import Pipeline, Seams
from .test_pack_import import (
    _EPISODE,
    _KEYS,
    _PACK,
    SHOW,
    _complete,
    _episodes,
    _grab,
    _paths,
    _pipeline,
)

_FACTS = MediaFacts("matroska", 1.0, None)


def _reading(
    tmp_path: Path,
    title: str,
    read: Callable[[Path], MediaFacts | None],
    *,
    age: float = UNREADABLE_SETTLE + 60,
) -> tuple[Pipeline, list[object]]:
    blocked: list[object] = []
    pipeline, _events = _pipeline(
        tmp_path,
        title,
        # The files are written now, so a later clock makes them this old.
        seams=Seams(
            read_source=read, block_release=blocked.append, file_clock=lambda: time.time() + age
        ),
    )
    return pipeline, blocked


def _no_video(_path: Path) -> MediaFacts | None:
    raise UnreadableVideo("Invalid data found when processing input")


def test_an_unreadable_episode_is_refused_and_its_release_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, blocked = _reading(tmp_path, _EPISODE, _no_video)
    record = _grab(pipeline, ("s01e05",))
    # A worse file is present: it stays rather than give way to a broken one.
    present = ItemFile(None, SHOW, "s01e05", "/tv/s01e05.mkv", "sdtv")
    pipeline.files.record(present)
    _complete(pipeline, monkeypatch, _episodes(5), _EPISODE)

    failed = pipeline.imports.import_completed(record.id)

    assert failed.state is AcquisitionState.FAILED
    assert failed.message == (
        f"{_EPISODE}.mkv: ffprobe finds no video in it, so the file is damaged or fake; "
        "release blocklisted"
    )
    assert len(blocked) == 1
    assert _paths(pipeline) == {"s01e05": "/tv/s01e05.mkv"}


@pytest.mark.parametrize("age", [0.0, -120.0], ids=["now", "a server clock ahead"])
def test_a_file_still_being_written_is_waited_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, age: float
) -> None:
    """A finished download being moved shows half-copied."""

    answers: list[Callable[[Path], MediaFacts | None]] = [_no_video, lambda _path: _FACTS]
    pipeline, blocked = _reading(tmp_path, _EPISODE, lambda path: answers.pop(0)(path), age=age)
    record = _grab(pipeline, ("s01e05",))
    _complete(pipeline, monkeypatch, _episodes(5), _EPISODE)

    held = pipeline.imports.import_completed(record.id)

    assert held.state is AcquisitionState.GRABBED
    assert "ffprobe finds no video in it yet" in held.message
    assert blocked == []
    assert pipeline.imports.import_completed(record.id).state is AcquisitionState.IMPORTED


def test_a_file_that_changes_while_it_is_read_is_not_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The copy ends during the read, and gets the original's old time back."""

    def finished_meanwhile(path: Path) -> MediaFacts | None:
        path.write_bytes(b"the whole episode")
        os.utime(path, (0, 0))
        return _no_video(path)

    pipeline, blocked = _reading(tmp_path, _EPISODE, finished_meanwhile)
    record = _grab(pipeline, ("s01e05",))
    _complete(pipeline, monkeypatch, _episodes(5), _EPISODE)

    assert pipeline.imports.import_completed(record.id).state is AcquisitionState.GRABBED
    assert blocked == []


def test_a_held_import_reads_an_unchanged_file_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads: list[str] = []

    def read(path: Path) -> MediaFacts | None:
        reads.append(path.name)
        return _FACTS

    pipeline, _blocked = _reading(tmp_path, _EPISODE, read)
    record = _grab(pipeline, ("s01e05",))
    [video] = _complete(pipeline, monkeypatch, _episodes(5), _EPISODE)
    # A library that cannot be written to holds the import.
    pipeline.library_root.mkdir(mode=0o500)

    for _poll in range(2):
        assert pipeline.imports.import_completed(record.id).state is AcquisitionState.GRABBED
    assert reads == [video.name]

    video.write_bytes(b"written again")
    assert pipeline.imports.import_completed(record.id).state is AcquisitionState.GRABBED
    assert reads == [video.name] * 2


@pytest.mark.parametrize("answer", [_FACTS, None], ids=["read", "no answer"])
def test_a_file_ffprobe_does_not_call_invalid_is_imported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: MediaFacts | None
) -> None:
    """No answer is what analysis off, no ffprobe, a timeout and a disk error give."""

    pipeline, blocked = _reading(tmp_path, _EPISODE, lambda _path: answer)
    record = _grab(pipeline, ("s01e05",))
    _complete(pipeline, monkeypatch, _episodes(5), _EPISODE)

    assert pipeline.imports.import_completed(record.id).state is AcquisitionState.IMPORTED
    assert blocked == []


def test_a_pack_imports_its_readable_videos_and_names_the_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipeline, blocked = _reading(
        tmp_path, _PACK, lambda path: _no_video(path) if "S01E03" in path.name else _FACTS
    )
    record = _grab(pipeline)
    _complete(pipeline, monkeypatch, _episodes(*range(1, 11)))

    imported = pipeline.imports.import_completed(record.id)

    assert imported.state is AcquisitionState.IMPORTED
    assert "S01E03.1080p.BluRay.x264-GRP.mkv: ffprobe finds no video in it" in imported.message
    assert set(_paths(pipeline)) == set(_KEYS) - {"s01e03"}
    assert blocked == []
