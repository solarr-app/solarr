"""Compat movie ``status`` is Radarr's, derived from release dates.

Radarr's ``SkyHookProxy.MapMovie`` (v6.3.0.10514) ignores the provider's status
text and reads only the cinema, physical and digital dates.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from solarr.compat.metadata import apply_movie_metadata, movie_lookup_payload, radarr_movie_status

from .compat_metadata import captured_blade_runner

NOW = datetime(2026, 6, 1, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    ("cinema", "physical", "digital", "expected"),
    [
        (None, None, None, "announced"),
        (date(2026, 7, 1), None, None, "announced"),
        (date(2026, 5, 1), None, None, "inCinemas"),
        # Ninety days after the cinema date with no other date known.
        (date(2026, 2, 1), None, None, "released"),
        # A later physical date keeps it in cinemas past the window.
        (date(2026, 2, 1), date(2026, 7, 1), None, "inCinemas"),
        (date(2026, 5, 1), None, date(2026, 5, 20), "released"),
        # A physical date reached without a cinema date.
        (None, date(2026, 6, 1), None, "released"),
        (None, date(2026, 6, 2), None, "announced"),
    ],
)
def test_status_follows_the_release_dates(
    cinema: date | None, physical: date | None, digital: date | None, expected: str
) -> None:
    metadata = replace(
        captured_blade_runner(),
        theatrical_release=cinema,
        physical_release=physical,
        digital_release=digital,
    )

    assert radarr_movie_status(metadata, NOW) == expected


def test_the_provider_status_text_is_not_the_answer() -> None:
    released_long_ago = replace(
        captured_blade_runner(),
        status="Post Production",
        theatrical_release=date(1982, 6, 25),
        physical_release=date(1983, 1, 1),
        digital_release=None,
    )
    undated = replace(
        released_long_ago,
        status="Released",
        theatrical_release=None,
        physical_release=None,
    )

    assert movie_lookup_payload(released_long_ago)["status"] == "released"
    assert apply_movie_metadata({"id": 1}, released_long_ago)["status"] == "released"
    assert movie_lookup_payload(undated)["status"] == "announced"
    assert apply_movie_metadata({"id": 1}, undated)["status"] == "announced"


def test_each_date_counts_from_its_midnight_as_radarr_compares_it() -> None:
    """``now > InCinema`` and ``now >= PhysicalRelease``, as MapMovie writes them."""

    cinema_only = replace(
        captured_blade_runner(),
        theatrical_release=date(2026, 3, 3),
        physical_release=None,
        digital_release=None,
    )
    midnight = datetime(2026, 3, 3, tzinfo=UTC)
    tick = timedelta(microseconds=1)
    window = midnight + timedelta(days=90)
    assert radarr_movie_status(cinema_only, midnight) == "announced"
    assert radarr_movie_status(cinema_only, midnight + tick) == "inCinemas"
    assert radarr_movie_status(cinema_only, window) == "inCinemas"
    assert radarr_movie_status(cinema_only, window + tick) == "released"

    physical = replace(cinema_only, theatrical_release=None, physical_release=date(2026, 3, 3))
    assert radarr_movie_status(physical, midnight - tick) == "announced"
    assert radarr_movie_status(physical, midnight) == "released"

    digital = replace(cinema_only, theatrical_release=None, digital_release=date(2026, 3, 3))
    assert radarr_movie_status(digital, midnight - tick) == "announced"
    assert radarr_movie_status(digital, midnight) == "released"

    # Non-UTC offset converts to UTC before comparing day boundaries.
    from datetime import timezone

    plus_two = timezone(timedelta(hours=2))
    assert (
        radarr_movie_status(physical, datetime(2026, 3, 3, 1, 59, tzinfo=plus_two)) == "announced"
    )
    assert radarr_movie_status(physical, datetime(2026, 3, 3, 2, 0, tzinfo=plus_two)) == "released"
    assert (
        radarr_movie_status(cinema_only, datetime(2026, 3, 3, 2, 0, tzinfo=plus_two)) == "announced"
    )
    assert (
        radarr_movie_status(cinema_only, datetime(2026, 3, 3, 2, 0, 0, 1, tzinfo=plus_two))
        == "inCinemas"
    )

    # Boundary dates at date.min and date.max remain valid without overflow.
    earliest = replace(
        cinema_only, theatrical_release=date.min, physical_release=None, digital_release=None
    )
    latest = replace(
        cinema_only, theatrical_release=date.max, physical_release=None, digital_release=None
    )
    assert radarr_movie_status(earliest, datetime(2026, 3, 3, tzinfo=UTC)) == "released"
    assert radarr_movie_status(latest, datetime(2026, 3, 3, tzinfo=UTC)) == "announced"
