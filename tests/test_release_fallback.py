"""What an automatic search does when a release's download link fails (issue #67).

The real acquisition service judges the releases a scripted indexer lists; the
scripted client answers each add by the release it was given.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from solarr.media import LibraryTarget
from solarr.plugin_channel import ScriptedCall
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionState,
    DispatchStatusUnknown,
    RejectionCategory,
    SearchFailure,
)
from solarr_plugin_api import DownloadHandle, DownloadRequest, Release, ReleaseFetchError
from tests.test_acquisition import Pipeline, Seams, _build_pipeline
from tests.test_search_outcomes import _only, _operations

FILM = LibraryTarget("movie", "blade-runner")
BEST = "Blade.Runner.1982.1080p.BluRay.x264-BEST"
NEXT = "Blade.Runner.1982.720p.BluRay.x264-NEXT"
LAST = "Blade.Runner.1982.720p.HDTV.x264-LAST"
BY_HAND = "Blade.Runner.1982.1080p.BluRay.x264-HAND"


def _release(title: str, *, host: str = "indexer.test", protocol: str = "torrent") -> Release:
    return Release(title, f"https://{host}/{title}.torrent", protocol=protocol)


def _offer(pipeline: Pipeline, *releases: Release) -> None:
    pipeline.channel.scripts[("*", "search")] = lambda _call: releases


def _answer(pipeline: Pipeline, failures: Mapping[str, Exception]) -> list[str]:
    """Fail the adds of these titles and take every other; the titles asked for."""

    asked: list[str] = []

    def add(call: ScriptedCall) -> object:
        request = call.arguments[0]
        assert isinstance(request, DownloadRequest)
        title = request.release.title
        asked.append(title)
        if title in failures:
            raise failures[title]
        return DownloadHandle(f"handle-{title}")

    pipeline.channel.scripts[("*", "add")] = add
    return asked


def _title(record: AcquisitionRecord) -> str | None:
    return None if record.release is None else record.release.title


def _dead(status: str = "HTTP 500 Internal Server Error") -> ReleaseFetchError:
    return ReleaseFetchError(status)


def test_a_dead_best_release_gives_way_to_the_next_in_the_same_search(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, _release(NEXT), _release(BEST))
    asked = _answer(pipeline, {BEST: _dead()})

    with _operations(tmp_path, pipeline) as store:
        record = pipeline.service.start(FILM, ("default",))
        operation = _only(store)

    assert asked == [BEST, NEXT]
    assert record.state is AcquisitionState.GRABBED
    assert _title(record) == NEXT
    assert record.search_failure is None
    assert (operation.outcome, operation.acquisition_id) == ("started", record.id)
    # Why the better one lost is kept with the acquisition.
    (lost,) = pipeline.service.get(record.id).rejections
    assert (lost.title, lost.indexer, lost.category) == (
        BEST,
        "controlled",
        RejectionCategory.OTHER,
    )
    assert "HTTP 500" in lost.reason


def test_a_temporary_failure_does_not_rule_the_release_out(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, _release(BEST), _release(NEXT))
    failures = {BEST: _dead("HTTP 429 Too Many Requests"), NEXT: _dead("timed out")}
    asked = _answer(pipeline, failures)

    first = pipeline.service.start(FILM, ("default",))
    failures.clear()
    second = pipeline.service.start(FILM, ("default",))

    assert first.search_failure is SearchFailure.RELEASE_NOT_FETCHED
    assert asked == [BEST, NEXT, BEST]
    assert second.state is AcquisitionState.GRABBED
    assert _title(second) == BEST


def test_a_release_that_failed_can_still_be_grabbed_by_hand(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, _release(BEST))
    failures = {BEST: _dead()}
    _answer(pipeline, failures)
    pipeline.service.start(FILM, ("default",))
    failures.clear()

    (candidate,) = pipeline.service.candidates(FILM, ("default",))
    assert candidate.accepted
    record = pipeline.service.grab_candidate(candidate.id)

    assert record.state is AcquisitionState.GRABBED
    assert _title(record) == BEST


def test_when_every_link_fails_the_best_release_stands_for_the_search(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, _release(LAST), _release(BEST), _release(NEXT))
    asked = _answer(pipeline, {title: _dead() for title in (BEST, NEXT, LAST)})

    record = pipeline.service.start(FILM, ("default",))

    assert asked == [BEST, NEXT, LAST]
    assert record.state is AcquisitionState.FAILED
    assert record.search_failure is SearchFailure.RELEASE_NOT_FETCHED
    assert _title(record) == BEST
    assert [lost.title for lost in record.rejections] == [NEXT, LAST]


@pytest.mark.parametrize("failures", [{}, {BEST: _dead()}])
def test_a_client_that_refuses_ends_the_search_and_blames_no_release(
    tmp_path: Path, failures: dict[str, Exception]
) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, _release(BEST), _release(NEXT), _release(LAST))
    refused = NEXT if failures else BEST
    asked = _answer(pipeline, failures | {refused: ConnectionError("connection refused")})

    record = pipeline.service.start(FILM, ("default",))

    assert asked == [*failures, refused]
    assert record.state is AcquisitionState.FAILED
    # None is what tells the sweep that the client is at fault.
    assert record.search_failure is None
    assert _title(record) == refused
    assert [lost.title for lost in record.rejections] == [*failures]


def test_a_client_that_never_answers_ends_the_search_uncertain(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, _release(BEST), _release(NEXT), _release(LAST))
    asked = _answer(pipeline, {BEST: _dead(), NEXT: TimeoutError("no answer")})

    with pytest.raises(DispatchStatusUnknown):
        pipeline.service.run_automatic(FILM, ("default",))

    assert asked == [BEST, NEXT]


def test_a_next_release_no_client_accepts_is_passed_over(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, _release(BEST), _release(NEXT, protocol="usenet"), _release(LAST))
    failures = {BEST: _dead(), LAST: _dead()}
    asked = _answer(pipeline, failures)

    failed = pipeline.service.start(FILM, ("default",))
    del failures[LAST]
    grabbed = pipeline.service.start(FILM, ("default",))

    assert asked == [BEST, LAST, BEST, LAST]
    # The missing client does not hide that the links failed.
    assert failed.search_failure is SearchFailure.RELEASE_NOT_FETCHED
    assert _title(grabbed) == LAST


def test_no_further_release_is_tried_without_time_for_a_whole_add(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, _release(BEST), _release(NEXT))
    asked = _answer(pipeline, {BEST: _dead()})

    record = pipeline.service.run_automatic(
        FILM, ("default",), operation_guard=lambda: 300.0 if not asked else 5.0
    ).record

    assert asked == [BEST]
    # The known failure is recorded, not an uncertain dispatch.
    assert record.search_failure is SearchFailure.RELEASE_NOT_FETCHED


def test_items_grabbed_by_hand_meanwhile_are_not_grabbed_again(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    _offer(pipeline, _release(BEST), _release(NEXT))
    asked: list[str] = []
    by_hand: list[AcquisitionRecord] = []

    def add(call: ScriptedCall) -> object:
        request = call.arguments[0]
        assert isinstance(request, DownloadRequest)
        asked.append(request.release.title)
        if request.release.title == BEST:
            by_hand.append(
                pipeline.service.grab(FILM, ("default",), _release(BY_HAND), "controlled")
            )
            raise _dead()
        return DownloadHandle(f"handle-{request.release.title}")

    pipeline.channel.scripts[("*", "add")] = add

    record = pipeline.service.start(FILM, ("default",))

    assert asked == [BEST, BY_HAND]
    assert record.search_failure is SearchFailure.RELEASE_NOT_FETCHED
    assert [(lost.title, lost.category) for lost in record.rejections] == [
        (NEXT, RejectionCategory.DOWNLOADING)
    ]
    assert [live.id for live in pipeline.service.live()] == [by_hand[0].id]


@pytest.mark.parametrize(("host", "waits"), [("indexer.test", [2.0]), ("other.test", [])])
def test_downloads_from_one_host_are_spaced(tmp_path: Path, host: str, waits: list[float]) -> None:
    paused: list[float] = []
    pause: Callable[[float], None] = paused.append
    pipeline = _build_pipeline(tmp_path, seams=Seams(pause=pause))
    _offer(pipeline, _release(BEST), _release(NEXT, host=host))
    _answer(pipeline, {BEST: _dead()})

    record = pipeline.service.start(FILM, ("default",))

    assert _title(record) == NEXT
    assert paused == waits
