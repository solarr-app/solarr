"""The change feed says what stopped being true, and nothing else (ADR-0037).

Two things are worth guarding here. The first is the mapping: every host fact
that a cached read depends on has to name the reads it invalidates, because a
fact that names too few leaves a reader looking at an answer the host knows is
wrong, and one that names too many turns a single write into a refetch storm.

The second is that publication cannot hurt the publisher. Writes happen on the
coordinator's thread, not the event loop, and a reader that stopped reading must
cost the host a few forgotten notices rather than an unbounded buffer or a
stalled write.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from pathlib import Path

import pytest

from solarr.acquisition.upgrades import ItemFileService
from solarr.changefeed import ChangeEvent, ChangeFeed, ChangeScope, publish_changes
from solarr.events import (
    AcquisitionGrabbed,
    AcquisitionRemoved,
    AcquisitionUpdated,
    DomainEvent,
    EventBus,
    ImportCompleted,
    ItemFileChanged,
    MediaKindSwitched,
    SearchOperationChanged,
    TargetAdded,
    TargetMonitoringChanged,
    TargetRefreshed,
    TargetRemoved,
)
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.library.target_removal import TargetRemovalService
from solarr.media import LibraryTarget, MediaItem, MovieEdition, MovieRecord
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import QualityRegistry
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.details import ItemMonitoringStore, TargetDetailStore
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolderStore
from solarr.storage.formats import CustomFormatStore
from solarr.storage.quality import QualityProfileStore

TARGET = LibraryTarget("movie", "arrival")


def _record() -> AcquisitionRecord:
    return AcquisitionRecord("1", TARGET, ("default",), AcquisitionState.GRABBED, "q", "m")


def _drain(feed: ChangeFeed, publish: Iterable[DomainEvent], bus: EventBus) -> list[ChangeEvent]:
    """Everything one reader is told when ``publish`` happens while it is attached."""

    async def run() -> list[ChangeEvent]:
        with feed.subscribe() as subscription:
            for event in publish:
                bus.publish(event)
            return list(await subscription.next(1.0))

    return asyncio.run(run())


def _scopes(events: Iterable[ChangeEvent]) -> set[ChangeScope]:
    return {event.scope for event in events}


# -- what a fact invalidates -------------------------------------------------


def test_a_target_appearing_or_leaving_invalidates_every_read_that_lists_it() -> None:
    bus = EventBus()
    feed = ChangeFeed()
    publish_changes(bus, feed)
    record = MovieRecord(
        TARGET, "Arrival", (), 2016, (MovieEdition(MediaItem(TARGET, "default"), is_default=True),)
    )

    for event in (
        TargetAdded(record),
        TargetRemoved(TARGET),
        TargetMonitoringChanged(TARGET),
        TargetRefreshed(TARGET),
    ):
        published = _drain(feed, (event,), bus)
        assert _scopes(published) == {
            ChangeScope.LIBRARY,
            ChangeScope.OVERVIEW,
            ChangeScope.CALENDAR,
            ChangeScope.TARGET,
        }, event
        assert {(notice.scope, notice.owner, notice.key) for notice in published} == {
            (ChangeScope.LIBRARY, None, None),
            (ChangeScope.OVERVIEW, None, None),
            (ChangeScope.CALENDAR, None, None),
            (ChangeScope.TARGET, "movie", "arrival"),
        }


def test_a_media_kind_switching_is_announced_as_that_alone() -> None:
    bus = EventBus()
    feed = ChangeFeed()
    publish_changes(bus, feed)

    published = _drain(feed, (MediaKindSwitched("audiobook"),), bus)

    assert [(notice.scope, notice.owner, notice.key) for notice in published] == [
        (ChangeScope.MEDIA_KINDS, None, None)
    ]


def test_an_acquisition_moving_invalidates_the_queue_its_history_and_the_home() -> None:
    bus = EventBus()
    feed = ChangeFeed()
    publish_changes(bus, feed)
    record = _record()

    for event in (
        AcquisitionGrabbed(record),
        AcquisitionUpdated(record),
        AcquisitionRemoved(record),
    ):
        assert _scopes(_drain(feed, (event,), bus)) == {
            ChangeScope.QUEUE,
            ChangeScope.HISTORY,
            ChangeScope.OVERVIEW,
            ChangeScope.TARGET,
            ChangeScope.ACTIVITY,
        }, event


def test_an_import_is_the_one_fact_that_moves_the_queue_and_the_library_together() -> None:
    bus = EventBus()
    feed = ChangeFeed()
    publish_changes(bus, feed)

    assert _scopes(_drain(feed, (ImportCompleted(_record()),), bus)) == {
        ChangeScope.QUEUE,
        ChangeScope.HISTORY,
        ChangeScope.OVERVIEW,
        ChangeScope.TARGET,
        ChangeScope.ACTIVITY,
        ChangeScope.LIBRARY,
    }


def test_a_search_starting_or_ending_nudges_only_the_activity_read() -> None:
    bus = EventBus()
    feed = ChangeFeed()
    publish_changes(bus, feed)

    # The activity read's cursor moved; the event itself is fetched from that
    # read, never carried here (ADR-0037 amendment).
    assert _scopes(_drain(feed, (SearchOperationChanged(TARGET),), bus)) == {ChangeScope.ACTIVITY}


def test_a_file_appearing_or_being_forgotten_invalidates_only_what_shows_files() -> None:
    bus = EventBus()
    feed = ChangeFeed()
    publish_changes(bus, feed)

    # Not the queue: what is on disk is not what is in flight, and a reader
    # watching the queue must not be made to refetch it by a rename.
    assert _scopes(_drain(feed, (ItemFileChanged(TARGET, "default"),), bus)) == {
        ChangeScope.LIBRARY,
        ChangeScope.TARGET,
    }


# -- publication cannot hurt the publisher -----------------------------------


def test_a_reader_that_stopped_reading_loses_its_oldest_notices_and_nothing_else() -> None:
    feed = ChangeFeed(capacity=2)

    async def run() -> tuple[tuple[ChangeEvent, ...], int]:
        with feed.subscribe() as subscription:
            for _ in range(5):
                feed.publish((ChangeScope.QUEUE,))
            return subscription.drain(), subscription.dropped

    kept, dropped = asyncio.run(run())
    assert [event.seq for event in kept] == [4, 5]
    assert dropped == 3


def test_a_departed_reader_is_no_longer_published_to() -> None:
    feed = ChangeFeed()

    async def run() -> int:
        with feed.subscribe():
            pass
        feed.publish((ChangeScope.QUEUE,))
        return feed.subscribers

    assert asyncio.run(run()) == 0


def test_a_write_from_another_thread_reaches_a_reader_on_the_loop() -> None:
    feed = ChangeFeed()

    async def run() -> tuple[ChangeEvent, ...]:
        with feed.subscribe() as subscription:
            await asyncio.to_thread(feed.publish, (ChangeScope.QUEUE,))
            return await subscription.next(2.0)

    assert [event.scope for event in asyncio.run(run())] == [ChangeScope.QUEUE]


def test_a_quiet_host_answers_a_wait_with_nothing_rather_than_hanging() -> None:
    feed = ChangeFeed()

    async def run() -> tuple[ChangeEvent, ...]:
        with feed.subscribe() as subscription:
            return await subscription.next(0.01)

    assert asyncio.run(run()) == ()


# -- the services announce what they did -------------------------------------


def _engine(tmp_path: Path):
    database = tmp_path / "solarr.db"
    migrate(database)
    return create_library_engine(database)


def test_editing_monitoring_announces_the_target_it_edited(tmp_path: Path) -> None:
    bus = EventBus()
    seen: list[LibraryTarget] = []
    bus.subscribe(TargetMonitoringChanged, lambda event: seen.append(event.target))
    engine = _engine(tmp_path)
    details = LibraryDetailService(
        TargetDetailStore(engine), ItemMonitoringStore(engine), WriteCoordinator(), bus
    )

    details.set_monitoring(TARGET, monitored=False)
    details.monitor_item(TARGET, "default", monitored=True)

    assert seen == [TARGET, TARGET]


def test_a_request_that_says_nothing_announces_nothing(tmp_path: Path) -> None:
    bus = EventBus()
    seen: list[LibraryTarget] = []
    bus.subscribe(TargetMonitoringChanged, lambda event: seen.append(event.target))
    engine = _engine(tmp_path)
    details = LibraryDetailService(
        TargetDetailStore(engine), ItemMonitoringStore(engine), WriteCoordinator(), bus
    )

    details.set_monitoring(TARGET)

    assert seen == []
    assert details.get(TARGET) is None
    assert details.monitored_items(TARGET) == {}


def test_recording_and_forgetting_a_file_both_announce_the_item(tmp_path: Path) -> None:
    bus = EventBus()
    seen: list[tuple[LibraryTarget, str]] = []
    bus.subscribe(ItemFileChanged, lambda event: seen.append((event.target, event.item_key)))
    engine = _engine(tmp_path)
    files = ItemFileService(ItemFileStore(engine), WriteCoordinator(), bus)

    files.record(ItemFile(None, TARGET, "default", "/movies/arrival.mkv", "bluray-1080p"))
    files.forget(TARGET, "default")

    assert seen == [(TARGET, "default"), (TARGET, "default")]


def test_removing_a_target_announces_it_once_the_removal_committed(tmp_path: Path) -> None:
    bus = EventBus()
    seen: list[LibraryTarget] = []
    bus.subscribe(TargetRemoved, lambda event: seen.append(event.target))
    engine = _engine(tmp_path)
    writes = WriteCoordinator()
    removals = TargetRemovalService(
        QualityProfileService(
            QualityRegistry(),
            QualityProfileStore(engine),
            writes,
            CustomFormatService(CustomFormatStore(engine), writes),
        ),
        ItemFileService(ItemFileStore(engine), writes),
        LibraryDetailService(TargetDetailStore(engine), ItemMonitoringStore(engine), writes),
        RootFolderService(RootFolderStore(engine), writes),
        writes,
        {"movie": lambda _target: None},
        bus,
    )

    removals.remove_owned(TARGET)

    assert seen == [TARGET]


def test_closing_the_feed_ends_every_wait_now_and_every_later_subscription() -> None:
    # The host closes its feed as it shuts down; a stream waiting out its
    # keepalive must not hold the server for those seconds.
    feed = ChangeFeed()

    async def run() -> tuple[bool, tuple[ChangeEvent, ...], bool, bool]:
        with feed.subscribe() as subscription:
            waiting = asyncio.create_task(subscription.next(60))
            await asyncio.sleep(0)
            await asyncio.to_thread(feed.close)
            async with asyncio.timeout(5):
                drained = await waiting
            ended = subscription.closed
        with feed.subscribe() as later:
            # Its wake-up has already run by the time it waits: a closed
            # subscription must not wait for one.
            await asyncio.sleep(0.05)
            async with asyncio.timeout(5):
                await later.next(60)
            return ended, drained, later.closed, feed.subscribers == 1

    ended, drained, later, attached = asyncio.run(run())
    assert ended and drained == () and later and attached


def test_a_closed_subscription_still_delivers_what_was_buffered() -> None:
    feed = ChangeFeed()

    async def run() -> tuple[ChangeEvent, ...]:
        with feed.subscribe() as subscription:
            feed.publish((ChangeScope.QUEUE,))
            feed.close()
            return await subscription.next(60)

    assert [event.scope for event in asyncio.run(run())] == [ChangeScope.QUEUE]


def test_a_wakeup_arriving_right_after_drain_check_is_not_cleared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Clearing the signal before checking state prevents a lost wakeup."""

    feed = ChangeFeed()

    async def run() -> tuple[tuple[ChangeEvent, ...], tuple[ChangeEvent, ...]]:
        with feed.subscribe() as subscription:
            real_drain_state = subscription._drain_state
            offered = False

            def racy_offer() -> tuple[tuple[ChangeEvent, ...], bool]:
                nonlocal offered
                state = real_drain_state()
                if not offered:
                    offered = True
                    subscription.offer(ChangeEvent(1, ChangeScope.QUEUE))
                    # Simulate the loop running call_soon_threadsafe(signal.set) before wait().
                    subscription._signal.set()
                return state

            monkeypatch.setattr(subscription, "_drain_state", racy_offer)
            async with asyncio.timeout(2):
                events = await subscription.next(60)

            closed = False

            def racy_close() -> tuple[tuple[ChangeEvent, ...], bool]:
                nonlocal closed
                state = real_drain_state()
                if not closed:
                    closed = True
                    subscription.close()
                    subscription._signal.set()
                return state

            monkeypatch.setattr(subscription, "_drain_state", racy_close)
            async with asyncio.timeout(2):
                ended = await subscription.next(60)
            return events, ended

    events, ended = asyncio.run(run())
    assert [event.scope for event in events] == [ChangeScope.QUEUE]
    assert ended == ()
