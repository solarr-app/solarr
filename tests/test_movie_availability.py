"""A movie's minimum availability and the automatic-acquisition gate (ADR-0060)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from solarr.acquisition.availability import AvailabilityGate
from solarr.acquisition.contract import AcquirableModule
from solarr.acquisition.search_sweep import SearchSweep, SearchSweepSettings, SweepConfiguration
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.media import (
    LibraryTarget,
    MediaItem,
    MinimumAvailability,
    MovieEdition,
    MovieModule,
    MovieRecord,
    TvModule,
)
from solarr.media.movie import movie_available
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.host_settings import HostSettingsStore
from solarr.storage.scheduled_tasks import SearchSweepStore
from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataResult

from .test_search_sweep import FakeAcquisitions, FakeModule, FakeUnmet, grab

TODAY = date(2026, 10, 11)
NOW = datetime(2026, 10, 11, 12, tzinfo=UTC)
FILM = LibraryTarget("movie", "film")
SHOW = LibraryTarget("tv", "show")
HEADERS = {"X-Api-Key": "api-secret"}


def metadata(
    theatrical_release: date | None = None,
    physical_release: date | None = None,
    digital_release: date | None = None,
) -> MetadataResult:
    return MetadataResult(
        MetadataKind.MOVIE,
        "Film",
        (MetadataIdentifier("tmdb", "1"),),
        theatrical_release=theatrical_release,
        physical_release=physical_release,
        digital_release=digital_release,
    )


def day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


def film(target: LibraryTarget = FILM, minimum: MinimumAvailability | None = None) -> MovieRecord:
    return MovieRecord(
        target,
        target.key.title(),
        (),
        2026,
        (MovieEdition(MediaItem(target, "default"), is_default=True),),
        minimum_availability=minimum,
    )


@pytest.mark.parametrize(
    ("minimum", "dates", "available"),
    (
        # Announced (and TBA, stored as announced) is available at once.
        (MinimumAvailability.ANNOUNCED, {}, True),
        # In cinemas waits for the cinema date, inclusive of the day itself.
        (MinimumAvailability.IN_CINEMAS, {"theatrical_release": day(0)}, True),
        (MinimumAvailability.IN_CINEMAS, {"theatrical_release": day(1)}, False),
        # Without a cinema date it falls through to the release rule.
        (MinimumAvailability.IN_CINEMAS, {"digital_release": day(-1)}, True),
        (MinimumAvailability.IN_CINEMAS, {}, False),
        # Released takes the earlier of the physical and digital dates.
        (
            MinimumAvailability.RELEASED,
            {"physical_release": day(5), "digital_release": day(0)},
            True,
        ),
        (
            MinimumAvailability.RELEASED,
            {"physical_release": day(-1), "digital_release": day(5)},
            True,
        ),
        (
            MinimumAvailability.RELEASED,
            {"physical_release": day(2), "digital_release": day(1)},
            False,
        ),
        # A home date decides even when the cinema date is long past.
        (
            MinimumAvailability.RELEASED,
            {"theatrical_release": day(-200), "digital_release": day(3)},
            False,
        ),
        # No home date: the cinema date plus 90 days.
        (MinimumAvailability.RELEASED, {"theatrical_release": day(-90)}, True),
        (MinimumAvailability.RELEASED, {"theatrical_release": day(-89)}, False),
        # No date at all is never available automatically.
        (MinimumAvailability.RELEASED, {}, False),
    ),
)
def test_upstream_is_available_over_release_dates(
    minimum: MinimumAvailability, dates: dict[str, date], available: bool
) -> None:
    assert movie_available(minimum, metadata(**dates), TODAY) is available


def test_no_recorded_metadata_is_no_date_and_a_delay_moves_only_real_dates() -> None:
    assert movie_available(MinimumAvailability.RELEASED, None, TODAY) is False
    assert movie_available(MinimumAvailability.ANNOUNCED, None, TODAY) is True
    released = metadata(digital_release=day(-2))
    assert movie_available(MinimumAvailability.RELEASED, released, TODAY, delay_days=2) is True
    assert movie_available(MinimumAvailability.RELEASED, released, TODAY, delay_days=3) is False
    # The announced sentinel ignores the delay, as upstream's MinValue does.
    assert movie_available(MinimumAvailability.ANNOUNCED, None, TODAY, delay_days=30) is True


def test_the_movie_module_states_its_policy_and_defaults_to_released() -> None:
    other = LibraryTarget("movie", "other")
    module = MovieModule("movie", (film(), film(other, MinimumAvailability.IN_CINEMAS)))

    default = module.availability(FILM, metadata(theatrical_release=day(-1)), TODAY)
    chosen = module.availability(other, metadata(theatrical_release=day(-1)), TODAY)

    assert (default.minimum, default.available, default.dated) == ("released", False, True)
    assert (chosen.minimum, chosen.available) == ("in_cinemas", True)
    assert default.stages == ("announced", "in_cinemas", "released")
    # No date at all reads apart from waiting for a known one.
    assert module.availability(FILM, metadata(), TODAY).dated is False
    assert module.availability(FILM, None, TODAY).dated is False


def test_the_gate_holds_back_only_a_module_with_a_policy() -> None:
    clock = lambda: NOW
    gate = AvailabilityGate(lambda target: None, clock=clock)

    held = gate.held(MovieModule("movie", (film(),)), FILM)
    assert held is not None
    assert (held.available, held.dated) == (False, False)
    assert (
        gate.held(MovieModule("movie", (film(minimum=MinimumAvailability.ANNOUNCED),)), FILM)
        is None
    )
    # A series has no such stage: TV keeps acquiring what has aired.
    assert gate.held(TvModule("tv", ()), SHOW) is None


def test_the_gate_judges_the_utc_day() -> None:
    """Upstream compares against `DateTime.UtcNow`: the release day starts at UTC midnight."""

    module = MovieModule("movie", (film(),))
    # 01:30 on the 11th two hours east of UTC is still the 10th in UTC.
    east = timezone(timedelta(hours=2))
    for now, available in (
        (datetime(2026, 10, 11, 1, 30, tzinfo=east), False),
        (datetime(2026, 10, 11, 0, 30, tzinfo=UTC), True),
    ):
        gate = AvailabilityGate(
            lambda target: metadata(digital_release=TODAY), clock=lambda now=now: now
        )
        assert (gate.held(module, FILM) is None) is available


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    database = tmp_path / "library.db"
    migrate(database)
    return create_library_engine(database)


def test_the_sweep_skips_a_movie_before_its_minimum_availability(engine: Engine) -> None:
    waiting = LibraryTarget("movie", "waiting")
    ready = LibraryTarget("movie", "ready")
    undated = LibraryTarget("movie", "undated")
    fetching = LibraryTarget("movie", "fetching")
    movies = MovieModule(
        "movie",
        (film(waiting), film(ready, MinimumAvailability.IN_CINEMAS), film(undated), film(fetching)),
    )
    shows = FakeModule("tv", {SHOW: {"aired": day(-1)}})
    unmet = FakeUnmet(
        [
            (SHOW, "aired"),
            (waiting, "default"),
            (ready, "default"),
            (undated, "default"),
            (fetching, "default"),
        ]
    )
    acquisitions = FakeAcquisitions()
    # A download already running counts as downloading, not as held back.
    acquisitions.grabbed.append(grab(fetching, "default"))
    settings = SearchSweepSettings(HostSettingsStore(engine))
    settings.update(SweepConfiguration(True, 6, 25))
    dates = {
        waiting: metadata(theatrical_release=day(-10), physical_release=day(30)),
        ready: metadata(theatrical_release=day(-10)),
    }
    # The sweep reads only the presentation side the fake implements.
    modules = cast("tuple[AcquirableModule, ...]", (shows, movies))
    sweep = SearchSweep(
        lambda: modules,
        unmet,
        acquisitions,
        SearchSweepStore(engine),
        settings,
        clock=lambda: NOW,
        availability=AvailabilityGate(dates.get, clock=lambda: NOW),
    )

    summary = sweep.run()

    assert sorted((target.key, key) for target, key, _ in acquisitions.searched) == [
        ("ready", "default"),
        ("show", "aired"),
    ]
    assert summary.endswith(
        "1 downloading, 0 not aired, 1 not yet available, 1 with no release date known"
    )

    # Its release date arrives: the next pass searches it.
    dates[waiting] = metadata(theatrical_release=day(-10), physical_release=day(0))
    acquisitions.searched.clear()
    sweep.run()
    assert ("waiting", "default") in [(target.key, key) for target, key, _ in acquisitions.searched]


def test_a_replacement_keeps_the_stored_minimum_availability(engine: Engine) -> None:
    store = LibraryStore(engine=engine)
    store.add_movie(film())
    assert store.movie_record(FILM).minimum_availability is MinimumAvailability.RELEASED

    store.set_minimum_availability(FILM, "in_cinemas")
    store.replace_movie(film())
    assert store.movie_record(FILM).minimum_availability is MinimumAvailability.IN_CINEMAS

    store.replace_movie(film(minimum=MinimumAvailability.ANNOUNCED))
    assert store.movie_record(FILM).minimum_availability is MinimumAvailability.ANNOUNCED

    with pytest.raises(ValueError):
        store.set_minimum_availability(FILM, "soon")
    with pytest.raises(LookupError):
        store.set_minimum_availability(LibraryTarget("movie", "absent"), "released")


def test_the_native_api_reads_and_edits_a_movie_s_minimum_availability(tmp_path: Path) -> None:
    app = create_app(tmp_path / "library.db", "api-secret")
    movie = {
        "key": "film",
        "title": "Film",
        "editions": [{"key": "default", "is_default": True}],
    }
    show = {
        "key": "show",
        "title": "Show",
        "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
    }
    with TestClient(app) as client:
        added = client.post("/api/v1/movies", headers=HEADERS, json=movie)
        assert added.status_code == 200, added.text
        assert added.json()["minimum_availability"] == "released"
        assert client.post("/api/v1/series", headers=HEADERS, json=show).status_code == 200

        before = client.get("/api/v1/library/movie/film", headers=HEADERS).json()
        edited = client.put(
            "/api/v1/library/movie/film/availability",
            headers=HEADERS,
            json={"minimum": "announced"},
        )
        reread = client.get("/api/v1/library/movie/film", headers=HEADERS).json()
        unknown = client.put(
            "/api/v1/library/movie/film/availability", headers=HEADERS, json={"minimum": "soon"}
        )
        series = client.get("/api/v1/library/tv/show", headers=HEADERS).json()
        refused = client.put(
            "/api/v1/library/tv/show/availability", headers=HEADERS, json={"minimum": "released"}
        )
        missing = client.put(
            "/api/v1/library/movie/absent/availability",
            headers=HEADERS,
            json={"minimum": "released"},
        )
        # The raw movie route keeps the stored stage when its body names none.
        replaced = client.put("/api/v1/movies/film", headers=HEADERS, json=movie)
        runtime = cast(Runtime, app.state.runtime)
        wired = (
            runtime.rss_sync._availability,
            runtime.search_sweep._availability,
        )

    # No provider dated it, so the default stage is not reached.
    assert before["availability"] == {
        "minimum": "released",
        "available": False,
        "stages": ["announced", "in_cinemas", "released"],
        "dated": False,
    }
    assert edited.status_code == 200, edited.text
    assert edited.json()["availability"]["minimum"] == "announced"
    assert reread["availability"] == {
        "minimum": "announced",
        "available": True,
        "stages": ["announced", "in_cinemas", "released"],
        "dated": False,
    }
    assert unknown.status_code == 422
    assert series["availability"] is None
    assert refused.status_code == 422
    assert missing.status_code == 404
    assert replaced.json()["minimum_availability"] == "announced"
    # Both automatic paths hold the host's gate (ADR-0060).
    assert all(isinstance(gate, AvailabilityGate) for gate in wired)
    assert wired[0] is wired[1]
