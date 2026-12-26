"""What Solarr remembers of its metadata sources instead of asking again (ADR-0083)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from solarr.host import WriteCoordinator
from solarr.metadata import ANSWER_LIFETIME, ANSWERS_HELD, MetadataProviderService
from solarr.plugin_channel import ScriptedCall, ScriptedPluginChannel
from solarr.plugins import ActivationError
from solarr.storage import PluginInstance, PluginInstanceStore, create_library_engine, migrate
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
