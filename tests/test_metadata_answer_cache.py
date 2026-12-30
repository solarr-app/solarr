"""What Solarr remembers of its metadata sources instead of asking again (ADR-0083)."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import pytest

from solarr.host import WriteCoordinator
from solarr.plugins.channel import ScriptedCall, ScriptedPluginChannel
from solarr.plugins.metadata import (
    ANSWER_LIFETIME,
    ANSWERS_HELD,
    AnswerCache,
    MetadataProviderService,
)
from solarr.plugins.registry import ActivationError
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataQuery,
)

from .conftest import pipeline_plugins

SERIES = MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "81189"))
SEARCH = MetadataQuery(MetadataKind.SERIES, "breaking")


@dataclass
class Clock:
    now: float = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class Host:
    """The metadata service over one controlled source, and how often that source was asked."""

    service: MetadataProviderService
    clock: Clock
    asked: int = 0
    #: Replaces the source's answer while set.
    answer: Callable[[], object] | None = None

    def count(self) -> int:
        """How often the source was asked since the last count."""

        asked, self.asked = self.asked, 0
        return asked


def _instance(name: str = "Mine") -> PluginInstance:
    return PluginInstance(None, "mine", name, "test.controlled-metadata", 1, {})


@pytest.fixture
def host(tmp_path: Path) -> Iterator[Host]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    clock, channel = Clock(), ScriptedPluginChannel()
    registry = pipeline_plugins().metadata_providers
    assert registry is not None
    service = MetadataProviderService(
        registry,
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        WriteCoordinator(),
        channel=channel,
        clock=clock,
    )
    service.add(_instance())
    host = Host(service, clock)

    def ask(call: ScriptedCall) -> object:
        host.asked += 1
        return call.proceed() if host.answer is None else host.answer()

    channel.scripts[("mine", "lookup")] = channel.scripts[("mine", "search")] = ask
    yield host
    engine.dispose()


def test_a_lookup_and_the_add_after_it_ask_the_source_once(host: Host) -> None:
    first = host.service.resolve_with_provider(SERIES)
    host.clock.now += ANSWER_LIFETIME - 1

    assert host.service.resolve_with_provider(SERIES) == first
    assert first[1] is not None
    assert host.count() == 1

    host.clock.now += 1
    assert host.service.resolve_with_provider(SERIES) == first
    assert host.count() == 1


def test_a_repeated_search_asks_the_source_once(host: Host) -> None:
    found = host.service.discover(SEARCH)

    assert found
    assert host.service.discover(SEARCH) == found
    assert host.count() == 1
    host.service.discover(MetadataQuery(MetadataKind.SERIES, "breaking", limit=1))
    assert host.count() == 1


def test_a_refresh_always_asks_the_source(host: Host) -> None:
    host.service.resolve_with_provider(SERIES)
    host.count()

    host.service.lookup("mine", SERIES)
    host.service.lookup("mine", SERIES)

    assert host.count() == 2


def test_a_failure_or_a_miss_is_asked_again(host: Host) -> None:
    def fail() -> object:
        raise ActivationError("the source is down")

    host.answer = fail
    with pytest.raises(ActivationError):
        host.service.resolve_with_provider(SERIES)
    host.answer = lambda: None
    assert host.service.resolve_with_provider(SERIES)[1] is None
    host.answer = tuple
    assert host.service.discover(SEARCH) == ()
    assert host.count() == 3

    host.answer = None
    assert host.service.resolve_with_provider(SERIES)[1] is not None
    assert host.service.discover(SEARCH)
    assert host.count() == 2


def test_a_changed_source_is_asked_again(host: Host) -> None:
    host.service.resolve_with_provider(SERIES)
    host.count()

    host.service.replace(_instance("Renamed"))
    host.service.resolve_with_provider(SERIES)

    assert host.count() == 1


def test_only_so_many_answers_are_held(host: Host) -> None:
    def search(number: int) -> None:
        # Folded alike by the source, so each finds the title, yet a question of its own.
        assert host.service.discover(MetadataQuery(MetadataKind.SERIES, "b", limit=number))

    for number in range(1, ANSWERS_HELD + 2):
        search(number)
    host.count()

    search(ANSWERS_HELD + 1)
    assert host.count() == 0
    search(1)
    assert host.count() == 1


def test_simultaneous_lookups_and_searches_ask_the_source_once(host: Host) -> None:
    entered, waiter_started, release = Event(), Event(), Event()

    def hold_once(call: ScriptedCall) -> object:
        host.asked += 1
        entered.set()
        assert release.wait(5)
        return call.proceed()

    channel = host.service.channel
    assert isinstance(channel, ScriptedPluginChannel)
    channel.scripts[("mine", "lookup")] = hold_once
    channel.scripts[("mine", "search")] = hold_once

    def wait_lookup() -> object:
        waiter_started.set()
        return host.service.resolve_with_provider(SERIES)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(host.service.resolve_with_provider, SERIES)
        assert entered.wait(5)
        second = pool.submit(wait_lookup)
        assert waiter_started.wait(5)
        time.sleep(0.02)
        release.set()
        assert first.result(timeout=5) == second.result(timeout=5)
    assert host.count() == 1

    entered.clear()
    waiter_started.clear()
    release.clear()

    def wait_search() -> object:
        waiter_started.set()
        return host.service.discover(SEARCH)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first_s = pool.submit(host.service.discover, SEARCH)
        assert entered.wait(5)
        second_s = pool.submit(wait_search)
        assert waiter_started.wait(5)
        time.sleep(0.02)
        release.set()
        assert first_s.result(timeout=5) == second_s.result(timeout=5)
    assert host.count() == 1


def test_simultaneous_failure_clones_errors_and_does_not_hold_the_failure(host: Host) -> None:
    entered, waiter_started, release = Event(), Event(), Event()

    def failing() -> object:
        entered.set()
        assert release.wait(5)
        raise ActivationError("source temporarily down")

    host.answer = failing

    def wait_lookup() -> object:
        waiter_started.set()
        return host.service.resolve_with_provider(SERIES)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(host.service.resolve_with_provider, SERIES)
        assert entered.wait(5)
        second = pool.submit(wait_lookup)
        assert waiter_started.wait(5)
        time.sleep(0.02)
        release.set()
        with pytest.raises(ActivationError, match="source temporarily down") as exc1:
            first.result(timeout=5)
        with pytest.raises(ActivationError, match="source temporarily down") as exc2:
            second.result(timeout=5)
    assert exc1.value is not exc2.value
    assert host.count() == 1

    # Failure was not cached: the next retry asks the source and succeeds.
    host.answer = None
    assert host.service.resolve_with_provider(SERIES)[1] is not None
    assert host.count() == 1


def test_a_source_change_during_an_in_flight_call_does_not_leak_the_old_answer(
    host: Host,
) -> None:
    entered, release = Event(), Event()
    channel = host.service.channel
    assert isinstance(channel, ScriptedPluginChannel)
    call_number = 0

    def scripted(call: ScriptedCall) -> object:
        nonlocal call_number
        call_number += 1
        host.asked += 1
        result = call.proceed()
        if call_number == 1:
            entered.set()
            assert release.wait(5)
        return result

    channel.scripts[("mine", "lookup")] = scripted

    with ThreadPoolExecutor(max_workers=2) as pool:
        old = pool.submit(host.service.resolve_with_provider, SERIES)
        assert entered.wait(5)
        host.service.replace(_instance("Renamed"))
        # New generation must not join the old flight and must ask the source anew.
        new_answer = host.service.resolve_with_provider(SERIES)
        release.set()
        assert old.result(timeout=5)[1] is not None
        assert new_answer[1] is not None
    assert host.count() == 2
    # Subsequent lookup on the new generation hits memory (not a third call).
    assert host.service.resolve_with_provider(SERIES) == new_answer
    assert host.count() == 0


def test_a_caller_with_answers_of_its_own_shares_none(host: Host) -> None:
    mine = AnswerCache(host.clock, lifetime=2 * ANSWER_LIFETIME, size=2)

    host.service.resolve_with_provider(SERIES)
    host.service.discover(SEARCH)
    host.count()
    host.service.resolve_with_provider(SERIES, answers=mine)
    host.service.discover(SEARCH, answers=mine)
    assert host.count() == 2

    host.clock.now += 2 * ANSWER_LIFETIME - 1
    host.service.resolve_with_provider(SERIES, answers=mine)
    host.service.discover(SEARCH, answers=mine)
    assert host.count() == 0
    host.service.resolve_with_provider(SERIES)
    assert host.count() == 1


def test_answers_of_one_media_type_do_not_serve_another(host: Host) -> None:
    mine = AnswerCache(host.clock, lifetime=ANSWER_LIFETIME, size=4)
    movie = MetadataLookup(MetadataKind.MOVIE, SERIES.identifier)

    assert host.service.resolve_with_provider(SERIES, answers=mine)[1] is not None
    assert host.service.resolve_with_provider(movie, answers=mine)[1] is None
    assert host.count() == 2


def test_callers_asking_at_once_share_one_question(host: Host) -> None:
    mine = AnswerCache(host.clock, lifetime=ANSWER_LIFETIME, size=4)

    with ThreadPoolExecutor(8) as pool:
        found = list(
            pool.map(lambda _: host.service.resolve_with_provider(SERIES, answers=mine), range(32))
        )

    assert len(set(found)) == 1
    assert host.count() == 1
