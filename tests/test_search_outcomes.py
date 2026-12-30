"""How an automatic search's result becomes its operation's outcome.

Each runs the real acquisition service behind the real operation owner, so
the outcome is decided from what the search produced and what the store kept,
never from how a message happens to be worded.
"""

from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from solarr.acquisition.search_operations import (
    SearchOperation,
    SearchOperationCoordinator,
    SearchTerminalError,
)
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.plugins.channel import PluginCallInterrupted, ScriptedCall
from solarr.queue import AcquisitionState, SearchFailure
from solarr.storage.database import create_library_engine
from solarr.storage.jobs import JobStore
from solarr.storage.search_operations import SearchOperationStore
from solarr.system.jobs import JobService
from solarr_plugin_api import ReleaseFetchError
from tests.test_acquisition import Pipeline, _build_pipeline, _keyed_release

FILM = LibraryTarget("movie", "blade-runner")


@contextmanager
def _operations(tmp_path: Path, pipeline: Pipeline) -> Generator[SearchOperationStore]:
    """Route the pipeline's automatic searches through a durable operation owner."""

    engine = create_library_engine(tmp_path / "library.db")
    store = SearchOperationStore(engine)
    with (
        JobService(JobStore(engine), WriteCoordinator()) as jobs,
        SearchOperationCoordinator(store, jobs, pipeline.service),
    ):
        yield store


def _only(store: SearchOperationStore) -> SearchOperation:
    (operation,) = store.list_target(FILM)
    return operation


def test_a_repeated_grab_of_the_active_transfer_is_reused(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)
    with _operations(tmp_path, pipeline) as store:
        first = pipeline.service.start(FILM, ("default",))
        repeated = pipeline.service.start(FILM, ("default",))

    assert repeated.id == first.id
    newest, oldest = store.list_target(FILM)
    # The first started the transfer; the second adopted it.
    assert (oldest.outcome, oldest.reused) == ("started", False)
    assert (newest.outcome, newest.reused) == ("reused", True)


def test_no_indexer_answering_is_a_failure_stored_with_the_record(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path, catalog="broken", extra_indexers=[("flaky", "broken")])
    with _operations(tmp_path, pipeline) as store:
        # Read back from the store: a caller waiting on the operation gets the
        # stored record, so the code must survive the round trip.
        record = pipeline.service.start(FILM, ("default",))

    assert record.state is AcquisitionState.FAILED
    assert record.search_failure is SearchFailure.INDEXERS_UNAVAILABLE
    assert pipeline.service.get(record.id).search_failure is SearchFailure.INDEXERS_UNAVAILABLE
    assert _only(store).outcome == "failed"


def test_answers_that_were_all_refused_are_no_result(tmp_path: Path) -> None:
    # The positive control for the failure above: indexers answered.
    pipeline = _build_pipeline(tmp_path)

    def wrong_film(call: ScriptedCall) -> object:
        del call
        return (_keyed_release("controlled", "Wrong.Film.1982.1080p.BluRay.x264-GRP"),)

    pipeline.channel.scripts[("*", "search")] = wrong_film
    with _operations(tmp_path, pipeline) as store:
        record = pipeline.service.start(FILM, ("default",))

    assert record.search_failure is SearchFailure.NOTHING_ACCEPTED
    assert _only(store).outcome == "no_result"


def test_a_chosen_release_the_client_refused_is_no_search_failure(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)

    def refuse(call: ScriptedCall) -> object:
        del call
        raise ConnectionError("client refused the add")

    pipeline.channel.scripts[("*", "add")] = refuse
    with _operations(tmp_path, pipeline) as store:
        record = pipeline.service.start(FILM, ("default",))

    assert record.state is AcquisitionState.FAILED
    assert record.release is not None
    assert record.search_failure is None
    assert _only(store).outcome == "failed"


def test_a_release_that_could_not_be_fetched_is_told_apart_from_a_refusing_client(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pipeline = _build_pipeline(tmp_path)
    errors: list[Exception] = [
        ReleaseFetchError("HTTP 500 from https://indexer.invalid/dl/s3cretpath"),
        ConnectionError("client refused the add"),
    ]

    def fail(call: ScriptedCall) -> object:
        del call
        raise errors.pop(0)

    pipeline.channel.scripts[("*", "add")] = fail
    with (
        _operations(tmp_path, pipeline) as store,
        caplog.at_level(logging.WARNING, logger="solarr.acquisition"),
    ):
        unfetched = pipeline.service.start(FILM, ("default",), quiet=True)
        refused = pipeline.service.start(FILM, ("default",), quiet=True)
        outcomes = [operation.outcome for operation in store.list_target(FILM)]

    assert unfetched.search_failure is SearchFailure.RELEASE_NOT_FETCHED
    assert unfetched.message.startswith("the release could not be fetched")
    assert "HTTP 500" in unfetched.message
    assert "download client" not in unfetched.message
    assert refused.search_failure is None
    assert refused.message.startswith("download client")
    assert outcomes == ["failed", "failed"]
    # One warning each, naming the release and never its link.
    assert unfetched.release is not None
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert all(unfetched.release.title in line for line in warnings)
    assert "could not be fetched" in warnings[0] and "download client" in warnings[1]
    assert "s3cretpath" not in unfetched.message + caplog.text


@pytest.mark.parametrize("kind", [ReleaseFetchError, ConnectionError])
@pytest.mark.parametrize(
    ("link", "quoted"),
    [
        ("magnet:?xt=urn:btih:aa&tr=https%3A%2F%2Ft.invalid%2Fs3cret%2Fannounce", None),
        ("https://indexer.invalid/dl/s3cret/a b", "/dl/s3cret/a b"),
    ],
)
def test_a_plugin_that_quotes_the_download_link_does_not_expose_it(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    kind: type[Exception],
    link: str,
    quoted: str | None,
) -> None:
    pipeline = _build_pipeline(tmp_path)

    def offered(call: ScriptedCall) -> object:
        del call
        return (replace(_keyed_release("controlled"), download_url=link),)

    def fail(call: ScriptedCall) -> object:
        del call
        raise kind(f"bad link {quoted or link!r}")

    pipeline.channel.scripts[("*", "search")] = offered
    pipeline.channel.scripts[("*", "add")] = fail
    with caplog.at_level(logging.WARNING, logger="solarr.acquisition"):
        record = pipeline.service.start(FILM, ("default",))

    assert "bad link" in record.message and "bad link" in caplog.text
    assert "s3cret" not in record.message + caplog.text


def test_a_dispatch_that_outlived_its_deadline_is_uncertain(tmp_path: Path) -> None:
    pipeline = _build_pipeline(tmp_path)

    def stall(call: ScriptedCall) -> object:
        del call
        raise TimeoutError("external call deadline exceeded")

    pipeline.channel.scripts[("*", "add")] = stall
    with _operations(tmp_path, pipeline) as store, pytest.raises(SearchTerminalError):
        pipeline.service.start(FILM, ("default",))

    operation = _only(store)
    assert (operation.outcome, operation.phase) == ("uncertain", "uncertain")


def test_an_add_whose_worker_stopped_mid_call_is_uncertain_not_refused(tmp_path: Path) -> None:
    """The client may have taken the download. Recording a refusal
    would free the items for a second grab beside an untracked transfer."""

    pipeline = _build_pipeline(tmp_path)

    def interrupted(call: ScriptedCall) -> object:
        del call
        raise PluginCallInterrupted("plugin restarted after stalled calls")

    pipeline.channel.scripts[("*", "add")] = interrupted
    with _operations(tmp_path, pipeline) as store, pytest.raises(SearchTerminalError):
        pipeline.service.start(FILM, ("default",))

    operation = _only(store)
    assert (operation.outcome, operation.phase) == ("uncertain", "uncertain")
    assert operation.acquisition_id is None
    assert not any(
        record.state is AcquisitionState.FAILED and record.release is not None
        for record in pipeline.service.list()
    )
