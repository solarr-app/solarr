from __future__ import annotations

import hashlib
import inspect
import textwrap
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from multiprocessing import popen_forkserver
from threading import Event
from time import monotonic, sleep

import pytest

from solarr.plugins.channel import (
    ChannelLimits,
    Generation,
    PluginCallInterrupted,
    PluginStarting,
    PluginUnavailable,
    ProcessPluginChannel,
)
from solarr.plugins.registry import ActivationError, ConfigurationError
from solarr_plugin_api import ProbeResult, ReleaseFetchError
from tests.channel_plugins import factory


@pytest.fixture
def channel() -> Generator[ProcessPluginChannel]:
    # A healthy call has room under a loaded machine; a test wanting expiry says so.
    result = ProcessPluginChannel(
        ChannelLimits(activation=3, call=10, grace=0.3, backoff=0.05, shutdown=0.1)
    )
    yield result
    result.shutdown()


EXPIRES = 0.08


def active(channel: ProcessPluginChannel) -> Generation:
    generation = Generation("test")
    channel.activate(generation, factory, {}, "metadata provider")
    return generation


def test_worker_keeps_adapter_state_and_does_not_pickle_it(channel: ProcessPluginChannel) -> None:
    generation = active(channel)
    assert channel.call(generation, "probe") == ProbeResult(True, "1")
    assert channel.call(generation, "probe") == ProbeResult(True, "2")


def test_invalid_and_oversized_results_fail_only_the_call(channel: ProcessPluginChannel) -> None:
    generation = active(channel)
    with pytest.raises(ActivationError, match="Serialization"):
        channel.call(generation, "lookup", ("invalid",), timeout=2)
    with pytest.raises(ActivationError, match="oversized"):
        channel.call(generation, "lookup", ("oversized",), timeout=2)
    assert channel.call(generation, "probe") == ProbeResult(True, "1")


def test_a_failed_release_fetch_keeps_its_meaning_across_the_worker(
    channel: ProcessPluginChannel,
) -> None:
    generation = Generation("client")
    channel.activate(generation, factory, {}, "download client")
    with pytest.raises(ReleaseFetchError, match="^HTTP 500$"):
        channel.call(generation, "add", ("dead link",))
    with pytest.raises(ActivationError, match="client refused"):
        channel.call(generation, "add", ("other",))


def test_expired_call_keeps_its_slot_and_late_answer_can_be_preserved(
    channel: ProcessPluginChannel,
) -> None:
    generation = active(channel)
    # The answer is late by design; a loaded machine must not turn it into a kill.
    channel.limits = replace(channel.limits, grace=10)
    received = Event()
    with pytest.raises(TimeoutError):
        channel.call(
            generation, "lookup", ("late",), timeout=EXPIRES, on_late=lambda _: received.set()
        )
    assert received.wait(10)
    assert channel.call(generation, "probe") == ProbeResult(True, "1")


def test_worker_exit_fails_call_and_restarts_after_backoff(channel: ProcessPluginChannel) -> None:
    generation = active(channel)
    # Long enough that the very next call is certainly inside it.
    channel.limits = replace(channel.limits, backoff=1)
    with pytest.raises(PluginUnavailable, match="exited"):
        channel.call(generation, "lookup", ("crash",), timeout=2)
    with pytest.raises(PluginUnavailable, match="backed off"):
        channel.call(generation, "probe")
    sleep(1.1)
    with pytest.raises(PluginStarting):
        channel.call(generation, "probe")
    until = monotonic() + 30
    while channel.status(generation)[0] == "starting" and monotonic() < until:
        sleep(0.01)
    assert channel.call(generation, "probe") == ProbeResult(True, "1")


def test_status_and_call_read_one_worker_state(channel: ProcessPluginChannel) -> None:
    """What ``status`` reports in each state is what ``call`` acts on."""

    generation = active(channel)
    assert channel.status(generation) == ("available", "adapter available")
    channel.limits = replace(channel.limits, backoff=1)
    with pytest.raises(PluginUnavailable):
        channel.call(generation, "lookup", ("crash",), timeout=2)

    backed_off = ("unavailable", "plugin worker crashed or stalled; restart is backed off")
    assert channel.status(generation) == backed_off
    with pytest.raises(PluginUnavailable, match="backed off"):
        channel.call(generation, "probe")
    sleep(1.1)
    # Restartable reads as backed off until a call restarts it.
    assert channel.status(generation) == backed_off
    with pytest.raises(PluginStarting, match="restarting"):
        channel.call(generation, "probe")
    assert channel.status(generation)[0] in {"starting", "available"}
    until = monotonic() + 30
    while channel.status(generation)[0] == "starting" and monotonic() < until:
        sleep(0.01)
    assert channel.status(generation) == ("available", "adapter available")

    channel.release(generation)
    assert channel.status(generation) == ("unavailable", "plugin generation released")
    with pytest.raises(PluginUnavailable, match="released"):
        channel.call(generation, "probe")


def test_a_call_in_flight_when_its_worker_stops_is_interrupted_not_refused(
    channel: ProcessPluginChannel,
) -> None:
    """The request may already have taken effect, so callers that change
    something outside (adding a download) must be able to tell."""

    generation = active(channel)
    channel.limits = replace(channel.limits, backoff=1)
    with pytest.raises(PluginCallInterrupted, match="exited"):
        channel.call(generation, "lookup", ("crash",), timeout=2)
    # Positive control: a call refused before it was ever sent is not.
    with pytest.raises(PluginUnavailable, match="backed off") as refused:
        channel.call(generation, "probe")
    assert not isinstance(refused.value, PluginCallInterrupted)


def test_full_pool_of_stalls_recycles_without_waiting_for_grace(
    channel: ProcessPluginChannel,
) -> None:
    generation = active(channel)
    channel.limits = replace(channel.limits, grace=10)
    with ThreadPoolExecutor(max_workers=4) as pool:
        calls = [
            pool.submit(channel.call, generation, "lookup", ("stall",), timeout=EXPIRES)
            for _ in range(4)
        ]
        for call in calls:
            with pytest.raises((TimeoutError, PluginUnavailable)):
                call.result(timeout=2)
    until = monotonic() + 5
    while channel.status(generation)[0] == "available" and monotonic() < until:
        sleep(0.01)
    assert channel.status(generation)[0] == "unavailable"


def test_stalled_activation_and_shutdown_are_bounded(channel: ProcessPluginChannel) -> None:
    channel.limits = replace(channel.limits, activation=0.2)
    started = monotonic()
    with pytest.raises((TimeoutError, PluginUnavailable)):
        channel.activate(Generation("stall"), factory, {"activation": "stall"}, "metadata provider")
    assert monotonic() - started < 5
    channel.limits = replace(channel.limits, activation=3)
    generation = active(channel)
    received = Event()
    with pytest.raises(TimeoutError):
        channel.call(
            generation, "lookup", ("stall",), timeout=EXPIRES, on_late=lambda _: received.set()
        )
    started = monotonic()
    channel.shutdown()
    assert monotonic() - started < 5
    assert not received.is_set()
    with pytest.raises(PluginUnavailable):
        channel.call(generation, "probe")


def test_factory_refusal_is_a_configuration_error(channel: ProcessPluginChannel) -> None:
    with pytest.raises(ConfigurationError, match="invalid setting"):
        channel.activate(
            Generation("refuse"), factory, {"activation": "refuse"}, "metadata provider"
        )


def test_entry_point_import_is_bounded_and_never_runs_in_host() -> None:
    import subprocess
    import sys

    from solarr.plugins.discovery import inspect_entry_point

    started = monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        inspect_entry_point("tests.slow_import_plugin:definition", "IndexerDefinition", 0.2)
    assert monotonic() - started < 5
    assert "tests.slow_import_plugin" not in sys.modules
    inspected = inspect_entry_point("tests.fake_indexer_plugin:definition", "IndexerDefinition")
    assert inspected.manifest.plugin_id == "example.external.fake"
    assert inspected.factory.module == "tests.fake_indexer_plugin"


def test_external_definition_uses_process_transport(channel: ProcessPluginChannel) -> None:
    from solarr.plugins.discovery import inspect_entry_point
    from solarr_plugin_api import IndexerQuery, Release

    factory_ref = inspect_entry_point(
        "tests.fake_indexer_plugin:definition", "IndexerDefinition"
    ).factory
    generation = Generation("external")
    channel.activate(
        generation,
        factory_ref,
        {"endpoint": "http://example.invalid", "token": "secret"},
        "indexer",
    )
    result = channel.call(generation, "search", (IndexerQuery("Example"),), timeout=2)
    assert isinstance(result, tuple) and isinstance(result[0], Release)
    assert result[0].title.startswith("Example")


def test_release_categories_round_trip_across_plugin_channel(
    channel: ProcessPluginChannel,
) -> None:
    from solarr.plugins.results import decode_result
    from solarr_plugin_api import Release

    generation = Generation("categories")
    channel.activate(generation, factory, {}, "indexer")
    result = channel.call(generation, "search", ("with_categories",), timeout=2)
    assert isinstance(result, tuple) and len(result) == 1
    assert isinstance(result[0], Release)
    assert result[0].categories == (3030,)

    legacy_json = (
        '[{"title":"Legacy.Release","download_url":"https://example.invalid/dl",'
        '"size":null,"info_url":null,"seeders":null,"protocol":"usenet",'
        '"peers":null,"published":null}]'
    )
    decoded = decode_result("indexer", "search", legacy_json)
    assert isinstance(decoded, tuple) and len(decoded) == 1
    assert isinstance(decoded[0], Release)
    assert decoded[0] == Release("Legacy.Release", "https://example.invalid/dl", protocol="usenet")
    assert decoded[0].categories == ()


def test_plugin_results_round_trips_audiobook_candidate_and_result() -> None:
    from datetime import date

    from solarr.plugins.results import decode_result, encode_result
    from solarr_plugin_api import (
        MetadataCandidate,
        MetadataCollection,
        MetadataCredit,
        MetadataIdentifier,
        MetadataKind,
        MetadataResult,
    )

    candidate = MetadataCandidate(
        MetadataKind.AUDIOBOOK,
        MetadataIdentifier("audible", "B08G9PRS1K"),
        "The Fellowship of the Ring",
        year=2021,
        authors=("J. R. R. Tolkien",),
        narrators=("Andy Serkis",),
        abridged=False,
    )
    encoded_candidates = encode_result("metadata provider", "search", (candidate,))
    assert decode_result("metadata provider", "search", encoded_candidates) == (candidate,)

    result = MetadataResult(
        MetadataKind.AUDIOBOOK,
        "The Fellowship of the Ring",
        (MetadataIdentifier("audible", "B08G9PRS1K"),),
        year=2021,
        runtime_minutes=1358,
        collection=MetadataCollection(
            "The Lord of the Rings",
            MetadataIdentifier("audible", "B07H2D1W3F"),
            position="1",
        ),
        credits=(
            MetadataCredit("author", "J. R. R. Tolkien"),
            MetadataCredit("narrator", "Andy Serkis"),
        ),
        publisher="HarperAudio",
        release_date=date(2021, 9, 16),
        abridged=False,
    )
    encoded_result = encode_result("metadata provider", "lookup", result)
    assert decode_result("metadata provider", "lookup", encoded_result) == result

    legacy_candidate_json = (
        '[{"kind":"movie","identifier":{"namespace":"tmdb","value":"120"},"title":"Legacy Film"}]'
    )
    assert decode_result("metadata provider", "search", legacy_candidate_json) == (
        MetadataCandidate(
            MetadataKind.MOVIE,
            MetadataIdentifier("tmdb", "120"),
            "Legacy Film",
        ),
    )

    legacy_result_json = (
        '{"kind":"movie","title":"Legacy Film",'
        '"identifiers":[{"namespace":"tmdb","value":"120"}],'
        '"collection":{"title":"Legacy Series",'
        '"identifier":{"namespace":"tmdb","value":"119"}}}'
    )
    assert decode_result("metadata provider", "lookup", legacy_result_json) == MetadataResult(
        MetadataKind.MOVIE,
        "Legacy Film",
        (MetadataIdentifier("tmdb", "120"),),
        collection=MetadataCollection("Legacy Series", MetadataIdentifier("tmdb", "119")),
    )


def test_repeated_worker_exit_retains_failure_count_until_a_success(
    channel: ProcessPluginChannel,
) -> None:
    generation = active(channel)
    for expected in (1, 2):
        with pytest.raises(PluginUnavailable):
            channel.call(generation, "lookup", ("crash",), timeout=2)
        assert channel.failures(generation) == expected
        sleep(0.15)
        with pytest.raises(PluginStarting):
            channel.call(generation, "probe")
        until = monotonic() + 30
        while channel.status(generation)[0] == "starting" and monotonic() < until:
            sleep(0.01)
    assert channel.call(generation, "probe") == ProbeResult(True, "1")
    assert channel.failures(generation) == 0


#: The standard library's `popen_forkserver.Popen._launch` that `_WorkerPopen._launch`
#: copies, by the digest of its normalized source: unchanged from Python 3.12 to 3.14.
_COPIED_LAUNCH = frozenset({"ae9fbf092ae9d262fefab23e4fb8e25a7f1eac2c09d9438673c214030b9bf2b1"})


def test_the_worker_start_still_matches_the_standard_library_it_copies() -> None:
    source = textwrap.dedent(inspect.getsource(vars(popen_forkserver.Popen)["_launch"]))
    normalized = "\n".join(line.rstrip() for line in source.splitlines())

    digest = hashlib.sha256(normalized.encode()).hexdigest()

    assert digest in _COPIED_LAUNCH, (
        "multiprocessing.popen_forkserver.Popen._launch changed in this Python; recheck"
        " _WorkerPopen._launch in src/solarr/plugin_channel.py against it, then add"
        f" {digest} here"
    )
