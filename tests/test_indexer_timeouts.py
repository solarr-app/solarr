"""An indexer's own timeout raises the host's limits for it, and for no other (ADR-0067)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from time import monotonic, sleep
from typing import Never

import pytest

from solarr.builtins import _newznab
from solarr.builtins._newznab import NewznabIndexer
from solarr.diagnostics import CheckStatus
from solarr.host import WriteCoordinator
from solarr.indexers import IndexerService
from solarr.plugin_channel import ScriptedCall, ScriptedPluginChannel
from solarr.plugins import discover_indexers
from solarr.storage import PluginInstance, PluginInstanceStore, create_library_engine, migrate
from solarr_plugin_api import INDEXER_KIND, ConfigField, IndexerQuery, ProbeResult

from .conftest import entry_point
from .test_diagnostics import FakeProviders, _finish, _jobs, _service
from .test_provider_backoff import FILM, STARTED, Clock, _backed_off_pipeline
from .test_rss_sync import build

BUILTINS = {
    "org.solarr.newznab": "solarr.builtins.newznab:definition",
    "org.solarr.torznab": "solarr.builtins.torznab:definition",
}


def _record(
    channel: ScriptedPluginChannel, method: str, *, fail: frozenset[str] = frozenset()
) -> dict[str, float]:
    """The limit each instance's ``method`` call was given; ``fail`` ones then time out."""

    limits: dict[str, float] = {}

    def recorded(call: ScriptedCall) -> object:
        limits[call.generation.instance] = call.timeout
        if call.generation.instance in fail:
            raise TimeoutError("plugin call deadline exceeded")
        return call.proceed()

    channel.scripts[("*", method)] = recorded
    return limits


def _pipeline_indexer(key: str, timeout: str | None) -> PluginInstance:
    configuration = {"endpoint": f"http://{key}.invalid"}
    if timeout is not None:
        configuration["timeout"] = timeout
    return PluginInstance(None, key, key.title(), "example.pipeline.indexer", 1, configuration)


@pytest.fixture
def builtins(tmp_path: Path) -> tuple[IndexerService, ScriptedPluginChannel]:
    database = tmp_path / "library.db"
    migrate(database)
    channel = ScriptedPluginChannel()
    service = IndexerService(
        discover_indexers(tuple(entry_point(key, value, "x") for key, value in BUILTINS.items())),
        PluginInstanceStore(create_library_engine(database), kind=INDEXER_KIND),
        WriteCoordinator(),
        channel=channel,
    )
    return service, channel


def _answered(_call: ScriptedCall) -> object:
    return ProbeResult(True, "indexer responded")


@pytest.mark.parametrize("plugin_id", BUILTINS)
@pytest.mark.parametrize(
    ("timeout", "limit"),
    [(None, 15.0), ("5", 15.0), ("45", 45.0), ("90", 90.0), ("600", 90.0), ("nan", 15.0)],
)
def test_a_connection_test_waits_the_longer_of_its_limit_and_the_indexers_timeout(
    builtins: tuple[IndexerService, ScriptedPluginChannel],
    plugin_id: str,
    timeout: str | None,
    limit: float,
) -> None:
    service, channel = builtins
    limits: list[float] = []

    def probed(call: ScriptedCall) -> object:
        limits.append(call.timeout)
        return _answered(call)

    channel.scripts[("*", "probe")] = probed
    configuration = {"url": "http://indexer.invalid", "api_key": "secret"}
    if timeout is not None:
        configuration["timeout"] = timeout

    # A candidate's Test, then the saved instance the health check probes.
    assert service.test(plugin_id, 1, configuration).ok
    service.add(PluginInstance(None, "one", "One", plugin_id, 1, configuration))
    assert service.probe("one").ok

    assert limits == [limit, limit]


@pytest.mark.parametrize(("timeout", "waited"), [(None, 10), ("90", 90), ("600", 90)])
def test_a_newznab_request_waits_up_to_ninety_seconds(
    monkeypatch: pytest.MonkeyPatch, timeout: str | None, waited: float
) -> None:
    # Replaced here only: outlasting the old 30 s maximum would take that long.
    asked: list[float] = []

    def refuse(_url: str, *, timeout: float) -> Never:
        asked.append(timeout)
        raise OSError("not contacted")

    monkeypatch.setattr(_newznab, "credential_urlopen", refuse)
    configuration = {"url": "http://indexer.invalid", "api_key": "secret"}
    if timeout is not None:
        configuration["timeout"] = timeout

    with pytest.raises(OSError, match="not contacted"):
        NewznabIndexer(configuration, protocol="usenet").search(IndexerQuery("arrival"))

    assert asked == [waited]


def test_a_search_gives_only_the_indexer_with_a_longer_timeout_longer(tmp_path: Path) -> None:
    pipeline, _backoff = _backed_off_pipeline(tmp_path, Clock(STARTED))
    pipeline.indexers.add(_pipeline_indexer("patient", "90"))
    pipeline.indexers.add(_pipeline_indexer("brisk", "5"))
    limits = _record(pipeline.channel, "search")

    pipeline.service.candidates(FILM, ("default",))

    assert limits.keys() == {"controlled", "patient", "brisk"}
    assert limits["patient"] == pytest.approx(90, abs=1)
    assert limits["brisk"] == pytest.approx(30, abs=1)
    assert limits["controlled"] == pytest.approx(30, abs=1)


@pytest.mark.parametrize(
    ("remaining", "limit", "level"),
    [
        (300.0, 90.0, 1),
        # Past the 30 s every indexer gets, yet short of this one's own limit.
        (50.0, 50.0, 0),
    ],
)
def test_the_search_deadline_still_cuts_a_longer_timeout_without_blaming_the_indexer(
    tmp_path: Path, remaining: float, limit: float, level: int
) -> None:
    pipeline, backoff = _backed_off_pipeline(tmp_path, Clock(STARTED + timedelta(hours=1)))
    pipeline.indexers.add(_pipeline_indexer("patient", "90"))
    limits = _record(pipeline.channel, "search", fail=frozenset({"patient"}))

    pipeline.service.run_automatic(FILM, ("default",), operation_guard=lambda: remaining)

    assert limits["patient"] == pytest.approx(limit, abs=1)
    assert backoff.get("patient").escalation_level == level


def test_a_feed_read_gives_only_the_indexer_with_a_longer_timeout_longer(tmp_path: Path) -> None:
    host = build(tmp_path, {"plain": "", "patient": ""})
    host.indexers.replace(
        PluginInstance(
            host.indexers.get("patient").instance.id,
            "patient",
            "Patient",
            "example.pipeline.feed",
            1,
            {"endpoint": "http://patient.invalid", "timeout": "75"},
        )
    )
    limits = _record(host.channel, "recent")

    host.sync.run()

    assert limits == {"plain": 30.0, "patient": 75.0}


def _after(seconds: float) -> Callable[[], ProbeResult]:
    def probe() -> ProbeResult:
        sleep(seconds)
        return ProbeResult(True, "answered")

    return probe


def test_the_health_check_waits_for_a_longer_timeout_and_still_cuts_off_the_others(
    tmp_path: Path,
) -> None:
    indexers = FakeProviders()
    # Checks run four at a time and three host checks come first, so this one
    # leaves the next two a batch of their own: the plain one's late answer is
    # already there when the wait for the patient one ends.
    indexers.add("quick", _after(0))
    indexers.add("patient", _after(0.9))
    indexers.add("plain", _after(0.6))
    indexers.answer_timeouts["patient"] = 5.0

    with _jobs(tmp_path) as jobs:
        service = _service(jobs, tmp_path, {"indexer": indexers}, [])
        started = monotonic()
        _finish(jobs, service)
        elapsed = monotonic() - started
        checks = {check.id: check for check in service.report().checks}

    assert elapsed < 4
    assert checks["indexer:patient"].status is CheckStatus.OK
    plain = checks["indexer:plain"]
    assert (plain.status, plain.guidance) == (CheckStatus.ERROR, "provider-timeout")


def test_a_secret_cannot_be_the_answer_timeout() -> None:
    with pytest.raises(ValueError, match="answer timeout"):
        ConfigField("token", secret=True, answer_timeout=True)
