"""Spot-checks that adapters assert what they claim.

A subtly wrong adapter would pass its corpus group for the wrong reason and
sit invisible. Here we monkeypatch the public API (corpus_map calls it via the
``sp`` module object, so module-attribute patching reaches every adapter) and
verify each helper family passes on a matching result and fails on a
mismatching one.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import corpus_map
import pytest

import solarr_parser as sp
from solarr_parser import (
    Episodes,
    Language,
    ParsedRelease,
    Quality,
    Resolution,
    Revision,
    Source,
)


def _release(**overrides: Any) -> ParsedRelease:
    base: dict[str, Any] = {
        "release_title": "raw",
        "title": "Show Title",
        "title_without_year": "Show Title",
        "normalized_title": "showtitle",
    }
    base.update(overrides)
    return ParsedRelease(**base)


def _returning[T](value: T) -> Callable[[str], T]:
    """A stand-in for a one-title parser API that answers ``value``."""
    return lambda _title: value


def _patch_parse(monkeypatch: pytest.MonkeyPatch, release: ParsedRelease | None) -> None:
    def parse(_title: str, *, context: object = None) -> ParsedRelease | None:
        return release

    monkeypatch.setattr(sp, "parse", parse)


# --- quality ------------------------------------------------------------------


def test_quality_adapter_passes_on_match(monkeypatch: pytest.MonkeyPatch) -> None:
    quality = Quality(
        source=Source.WEBDL, resolution=Resolution.R1080, revision=Revision(version=2)
    )
    monkeypatch.setattr(sp, "parse_quality", _returning(quality))
    adapter = corpus_map._quality(source=Source.WEBDL, resolution=Resolution.R1080)
    adapter({"title": "x", "proper": True})


def test_quality_adapter_fails_on_wrong_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    quality = Quality(source=Source.WEBDL, resolution=Resolution.R720)
    monkeypatch.setattr(sp, "parse_quality", _returning(quality))
    adapter = corpus_map._quality(source=Source.WEBDL, resolution=Resolution.R1080)
    with pytest.raises(AssertionError):
        adapter({"title": "x"})


def test_quality_adapter_fails_on_wrong_proper(monkeypatch: pytest.MonkeyPatch) -> None:
    quality = Quality(source=Source.DVD)  # revision.version == 1
    monkeypatch.setattr(sp, "parse_quality", _returning(quality))
    adapter = corpus_map._quality(source=Source.DVD)
    with pytest.raises(AssertionError):
        adapter({"title": "x", "proper": True})


def test_sd_quality_accepts_any_sd_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    for resolution in (Resolution.UNKNOWN, Resolution.R480, Resolution.R576):
        quality = Quality(source=Source.TV, resolution=resolution)
        monkeypatch.setattr(sp, "parse_quality", _returning(quality))
        corpus_map._sd_quality({"title": "x", "proper": False})


def test_sd_quality_rejects_hd(monkeypatch: pytest.MonkeyPatch) -> None:
    quality = Quality(source=Source.TV, resolution=Resolution.R720)
    monkeypatch.setattr(sp, "parse_quality", _returning(quality))
    with pytest.raises(AssertionError):
        corpus_map._sd_quality({"title": "x"})


def test_repack_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    quality = Quality(revision=Revision(version=2, is_repack=True))
    monkeypatch.setattr(sp, "parse_quality", _returning(quality))
    corpus_map._repack({"title": "x", "version": 2})
    with pytest.raises(AssertionError):
        corpus_map._repack({"title": "x", "version": 3})


def test_adapter_requires_expectation_keys_before_api_call() -> None:
    # Missing fixture key must KeyError even though parse_quality is a stub:
    # expectations are built before the API call, so table bugs surface today.
    with pytest.raises(KeyError):
        corpus_map._revision_version({"title": "x"})  # no "version" key


# --- language -----------------------------------------------------------------


def test_languages_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sp, "parse_languages", _returning((Language.FRENCH, Language.ENGLISH)))
    adapter = corpus_map._languages(Language.ENGLISH, Language.FRENCH)
    adapter({"postTitle": "x"})  # order-insensitive
    with pytest.raises(AssertionError):
        corpus_map._languages(Language.ENGLISH)({"postTitle": "x"})


def test_languages_containment_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        sp,
        "parse_languages",
        _returning((Language.FRENCH, Language.ENGLISH)),
    )
    corpus_map._languages(Language.FRENCH, contain=True)({"postTitle": "x"})


def test_languages_exclusion_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        sp,
        "parse_languages",
        _returning((Language.GERMAN, Language.ENGLISH)),
    )
    corpus_map._languages(Language.GERMAN, contain=True, absent=(Language.ORIGINAL,))(
        {"postTitle": "x"}
    )
    with pytest.raises(AssertionError):
        corpus_map._languages(Language.GERMAN, contain=True, absent=(Language.ENGLISH,))(
            {"postTitle": "x"}
        )


def test_iso_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    def from_iso639(_cls: type[Language], _code: str) -> Language:
        return Language.ENGLISH

    monkeypatch.setattr(Language, "from_iso639", classmethod(from_iso639))
    corpus_map._iso(Language.ENGLISH)({"isoCode": "en"})
    with pytest.raises(AssertionError):
        corpus_map._iso(Language.FRENCH)({"isoCode": "en"})
    corpus_map._iso_not_portuguese({"isoCode": "en"})


# --- episodes -----------------------------------------------------------------


def test_single_episode_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    release = _release(episodes=Episodes(seasons=(2,), numbers=(5,)))
    _patch_parse(monkeypatch, release)
    corpus_map._single_episode(
        {"postTitle": "x", "title": "Show Title", "seasonNumber": 2, "episodeNumber": 5}
    )
    with pytest.raises(AssertionError):
        corpus_map._single_episode(
            {"postTitle": "x", "title": "Show Title", "seasonNumber": 2, "episodeNumber": 6}
        )


def test_single_episode_zero_means_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    release = _release(episodes=Episodes())
    _patch_parse(monkeypatch, release)
    corpus_map._single_episode({"postTitle": "x", "seasonNumber": 0, "episodeNumber": 0})


def test_episode_adapter_fails_on_missing_facet(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_parse(monkeypatch, _release(episodes=None))
    with pytest.raises(AssertionError):
        corpus_map._single_episode({"postTitle": "x", "seasonNumber": 1, "episodeNumber": 1})


def test_absolute_special_zero_sentinel(monkeypatch: pytest.MonkeyPatch) -> None:
    release = _release(episodes=Episodes(is_special=True, absolute_numbers=()))
    _patch_parse(monkeypatch, release)
    corpus_map._absolute_special({"postTitle": "x", "absoluteEpisodeNumber": 0})
    # a parser that literally returns (0,) must NOT pass
    bad = _release(episodes=Episodes(is_special=True, absolute_numbers=(0,)))
    _patch_parse(monkeypatch, bad)
    with pytest.raises(AssertionError):
        corpus_map._absolute_special({"postTitle": "x", "absoluteEpisodeNumber": 0})


def test_daily_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    import datetime

    release = _release(episodes=Episodes(air_date=datetime.date(2019, 3, 7), daily_part=2))
    _patch_parse(monkeypatch, release)
    corpus_map._daily({"postTitle": "x", "year": 2019, "month": 3, "day": 7, "part": 2})
    with pytest.raises(AssertionError):
        corpus_map._daily({"postTitle": "x", "year": 2019, "month": 3, "day": 8})


def test_crap_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_parse(monkeypatch, None)
    corpus_map._crap()({"title": "garbage"})
    _patch_parse(monkeypatch, _release())
    with pytest.raises(AssertionError):
        corpus_map._crap()({"title": "garbage"})


# --- movie / title -------------------------------------------------------------


def test_movie_title_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_parse(monkeypatch, _release(title="Prometheus"))
    corpus_map._movie_title({"postTitle": "x", "title": "Prometheus"})
    with pytest.raises(AssertionError):
        corpus_map._movie_title({"postTitle": "x", "title": "Other"})


def test_german_movie_empty_edition_means_none(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_parse(monkeypatch, _release(title="Film", year=2010, edition=None))
    corpus_map._german_movie({"postTitle": "x", "title": "Film", "year": 2010, "edition": ""})


def test_normalized_series_name_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sp, "parse_series_name", _returning("series911"))
    # the expected side is cleaned too (ADR-0004), so the fixture's
    # pre-cleaned "series 911" literal matches
    corpus_map._normalized_series_name({"postTitle": "x", "title": "series 911"})
    corpus_map._normalized_series_name({"postTitle": "x", "title": "series911"})
    with pytest.raises(AssertionError):
        corpus_map._normalized_series_name({"postTitle": "x", "title": "series912"})


def test_scene_name_adapters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sp, "is_scene_name", _returning(True))
    corpus_map._is_scene_name(True)({"title": "x"})
    with pytest.raises(AssertionError):
        corpus_map._is_scene_name(False)({"title": "x"})
    monkeypatch.setattr(sp, "parse_scene_name", _returning("Some.Movie-Pate"))
    corpus_map._scene_name({"title": "Some.Movie-Pate_", "result": "Some.Movie-Pate"})
    with pytest.raises(AssertionError):
        corpus_map._scene_name({"title": "Some.Movie-Pate_", "result": "Some.Movie-Pate_"})


def test_possible_special_episode_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sp, "is_possible_special_episode", _returning(False))
    corpus_map._possible_special_episode(False)({"title": "x"})
    with pytest.raises(AssertionError):
        corpus_map._possible_special_episode(True)({"title": "x"})


def test_release_group_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sp, "parse_release_group", _returning("LOL"))
    corpus_map._release_group({"title": "x", "expected": "LOL"})
    with pytest.raises(AssertionError):
        corpus_map._release_group({"title": "x", "expected": "KILLERS"})
    # groups where upstream expects null use a missing "expected" key
    monkeypatch.setattr(sp, "parse_release_group", _returning(None))
    corpus_map._release_group({"title": "x"})


# --- expectations file: a mistyped entry must fail, not pass every case -------


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (
            {"category": "quality", "check": "quality", "option": {"source": "Source.DVD"}},
            "unknown keys",
        ),
        ({"category": "quality", "check": "quality", "deferred": "later"}, "exactly one of"),
        ({"deferred": ""}, "empty deferred"),
        ({"category": "quality"}, "exactly one of"),
        ({"deferred": "later", "category": "quality"}, "takes no check keys"),
        ({"check": "edition"}, "needs a category"),
        ({"category": "movie", "check": "edition", "expect": ["x"]}, "takes no expectation"),
        ({"category": "quality", "check": "no_such_check"}, "unknown check"),
        ({"category": "quality", "check": "quality"}, "states what it expects"),
        (
            {"category": "quality", "check": "quality", "options": {"input_key": "title"}},
            "states what it expects",
        ),
    ],
)
def test_malformed_expectation_entry_is_rejected(entry: dict[str, object], message: str) -> None:
    with pytest.raises(AssertionError, match=message):
        corpus_map._spec(entry)


_DIVERGENCE = {"project": "p", "fixture": "f", "group": "g", "case": 1, "reason": "why"}


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({**_DIVERGENCE, "cases": 2}, "a divergence states"),
        (
            {key: value for key, value in _DIVERGENCE.items() if key != "case"},
            "a divergence states",
        ),
        ({**_DIVERGENCE, "reason": ""}, "empty reason"),
    ],
)
def test_malformed_divergence_is_rejected(entry: dict[str, object], message: str) -> None:
    with pytest.raises(AssertionError, match=message):
        corpus_map._divergence(entry, {})


def test_repeated_divergence_is_rejected() -> None:
    known = dict([corpus_map._divergence(_DIVERGENCE, {})])
    with pytest.raises(AssertionError, match="stated twice"):
        corpus_map._divergence(_DIVERGENCE, known)


def test_duplicate_expectation_key_is_rejected() -> None:
    import yaml

    with pytest.raises(AssertionError, match="duplicate keys"):
        yaml.load("groups:\n  a: 1\n  a: 2\n", corpus_map._NoDuplicateKeys)
