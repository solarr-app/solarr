from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from solarr.events import EventBus, TargetAdded
from solarr.media import LibraryTarget, MediaItem, MovieEdition, MovieRecord


def _event(key: str = "movie") -> TargetAdded:
    target = LibraryTarget("movie", key)
    return TargetAdded(
        MovieRecord(
            target,
            "Movie",
            (),
            2026,
            (MovieEdition(MediaItem(target, "default"), is_default=True),),
        )
    )


def test_publish_calls_matching_subscribers_in_subscription_order() -> None:
    bus = EventBus()
    calls: list[str] = []
    bus.subscribe(TargetAdded, lambda _event: calls.append("first"))
    bus.subscribe(TargetAdded, lambda _event: calls.append("second"))

    bus.publish(_event())

    assert calls == ["first", "second"]


def test_unsubscribe_removes_only_the_selected_subscription() -> None:
    bus = EventBus()
    calls: list[str] = []
    removed = bus.subscribe(TargetAdded, lambda _event: calls.append("removed"))
    bus.subscribe(TargetAdded, lambda _event: calls.append("kept"))

    bus.unsubscribe(removed)
    bus.publish(_event())

    assert calls == ["kept"]


def test_subscriber_failure_does_not_escape_or_skip_later_subscribers() -> None:
    bus = EventBus()
    calls: list[str] = []

    def fail(_event: TargetAdded) -> None:
        calls.append("failed")
        raise RuntimeError("subscriber failed")

    bus.subscribe(TargetAdded, fail)
    bus.subscribe(TargetAdded, lambda _event: calls.append("continued"))

    bus.publish(_event())

    assert calls == ["failed", "continued"]


def test_subscriptions_and_publication_are_safe_from_multiple_threads() -> None:
    bus = EventBus()
    publishing = Event()
    continue_publishing = Event()
    callback_timed_out = Event()
    received: list[tuple[str, str]] = []

    def first(event: TargetAdded) -> None:
        received.append(("first", event.record.target.key))
        if event.record.target.key == "during-mutation":
            publishing.set()
            if not continue_publishing.wait(10):
                callback_timed_out.set()

    first_subscription = bus.subscribe(TargetAdded, first)
    removed = bus.subscribe(
        TargetAdded, lambda event: received.append(("removed", event.record.target.key))
    )

    def mutate_subscriptions() -> None:
        bus.unsubscribe(removed)
        bus.subscribe(TargetAdded, lambda event: received.append(("late", event.record.target.key)))

    with ThreadPoolExecutor(max_workers=2) as executor:
        current = executor.submit(bus.publish, _event("during-mutation"))
        assert publishing.wait(30)
        mutation = executor.submit(mutate_subscriptions)
        try:
            mutation.result(timeout=5)
        finally:
            continue_publishing.set()
        current.result(timeout=1)

    assert not callback_timed_out.is_set()
    bus.publish(_event("after-mutation"))

    assert received == [
        ("first", "during-mutation"),
        ("removed", "during-mutation"),
        ("first", "after-mutation"),
        ("late", "after-mutation"),
    ]

    with ThreadPoolExecutor(max_workers=8) as executor:
        tuple(executor.map(bus.publish, (_event(str(value)) for value in range(100))))

    concurrent = Counter(received[4:])
    assert concurrent == Counter(
        (subscriber, str(value)) for value in range(100) for subscriber in ("first", "late")
    )
    bus.unsubscribe(first_subscription)
