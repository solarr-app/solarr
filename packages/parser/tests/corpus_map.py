"""The checks the corpus harness runs, and the registry that assigns them.

Which check a corpus group gets and what it expects is data, in
``corpus_expectations.yaml`` (format in ``README.md``): expected values are
literal there, never derived by parsing group names at runtime. This module
holds only the Python that implements each check. Every
``(project, fixture, group)`` in the corpus MUST have an entry; a
reconciliation test enforces it, so re-extracting the corpus forces triage of
new groups.

Adapter convention: read every case key into locals FIRST, then call the
public API, then assert — so a broken adapter (KeyError on a fixture key, bad
expectation table) fails on its own step and is distinguishable from a parser
mismatch. Upstream's C# scalars are total (``year: 0``/``hash: ''`` mean
"absent") where our fields are optional; adapters translate at this boundary
(ADR-0003) rather than teaching either side the other's convention.

Out-of-scope entries are frozen as of ADR-0001. Adding one later requires an
ADR amendment; the Phase 0 exit gate's denominator is mapped + deferred.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, override

import yaml
from corpus_loader import GroupKey

import solarr_parser as sp
from solarr_parser import Detection, Language, Modifier, Resolution, Source

# Harness-side transformation only (ADR-0004 Decision 2): the *assertion*
# targets public API, but reproducing upstream's expected-side cleaning needs
# the same cleaner the parser uses, so the two cannot drift apart.

Case = Mapping[str, Any]
Adapter = Callable[[Case], None]


@dataclass(frozen=True)
class Mapped:
    category: str
    adapter: Adapter


@dataclass(frozen=True)
class Deferred:
    reason: str


@dataclass(frozen=True)
class OutOfScope:
    reason: str


GroupSpec = Mapped | Deferred | OutOfScope

EXPECTATIONS_FILE = Path(__file__).parent / "corpus_expectations.yaml"

REGISTRY: dict[GroupKey, GroupSpec] = {}


@dataclass(frozen=True)
class KnownDivergence:
    """A single case whose upstream expectation contradicts other corpus
    groups, so no implementation can satisfy both (ADR-0005). The group stays
    Mapped; the harness marks just this case ``xfail(strict=True)`` — if it
    ever starts passing, the contradicting groups must have broken."""

    reason: str


DIVERGENT_CASES: dict[tuple[GroupKey, int], KnownDivergence] = {}


# --- shared assertion helpers -----------------------------------------------


def _first(numbers: tuple[int, ...]) -> int:
    """Upstream models 'no season/episode' as 0; we model it as an empty
    tuple. Treat both as equivalent when checking a scalar expectation."""
    return numbers[0] if numbers else 0


def _parsed(case: Case, key: str = "postTitle") -> sp.ParsedRelease:
    title = case[key]
    release = sp.parse(title)
    assert release is not None, f"parse() returned None for {title!r}"
    return release


def _episodes_of(release: sp.ParsedRelease) -> sp.Episodes:
    assert release.episodes is not None, "expected the TV numbering facet"
    return release.episodes


def _check_title(release: sp.ParsedRelease, case: Case) -> None:
    if "title" in case:
        assert release.title == case["title"]


# --- adapter factories: quality ----------------------------------------------


def _quality(
    source: Source | None = None,
    resolution: Resolution | None = None,
    modifier: Modifier | None = None,
    input_key: str = "title",
) -> Adapter:
    stated = (source, resolution, modifier)
    assert stated != (None, None, None), "a quality check states what it expects"

    def adapter(case: Case) -> None:
        title = case[input_key]
        proper = case.get("proper")
        quality = sp.parse_quality(title)
        if source is not None:
            assert quality.source is source
        if resolution is not None:
            assert quality.resolution is resolution
        if modifier is not None:
            assert quality.modifier is modifier
        if proper is not None:
            assert quality.revision.version == (2 if proper else 1)

    return adapter


def _sd_quality(case: Case) -> None:
    """Upstream SDTV is a catch-all bucket (480p, 360p, extension-only …);
    we assert the tier, not one resolution."""
    title = case["title"]
    proper = case.get("proper")
    quality = sp.parse_quality(title)
    assert quality.resolution <= Resolution.R576
    if proper is not None:
        assert quality.revision.version == (2 if proper else 1)


def _revision_version(case: Case) -> None:
    title, version = case["title"], case["version"]
    assert sp.parse_quality(title).revision.version == version


def _revision_real(case: Case) -> None:
    title, reality = case["title"], case["reality"]
    assert sp.parse_quality(title).revision.real == reality


def _repack(case: Case) -> None:
    title, version = case["title"], case["version"]
    is_repack = case.get("isRepack", True)
    revision = sp.parse_quality(title).revision
    assert revision.is_repack == is_repack
    assert revision.version == version


def _quality_detection(source_detection: Detection, resolution_detection: Detection) -> Adapter:
    """Upstream asserts *how* source/resolution were determined, not the
    resulting values — the expectation lives in the test method body, not
    per-case fixture data, since it is the same for every case in the group."""

    def adapter(case: Case) -> None:
        title = case["title"]
        quality = sp.parse_quality(title)
        assert quality.source_detection is source_detection
        assert quality.resolution_detection is resolution_detection

    return adapter


def _quality_from_extension(case: Case) -> None:
    title = case["title"]
    quality = sp.parse_quality(title)
    assert quality.source is not Source.UNKNOWN or quality.resolution is not Resolution.UNKNOWN
    assert quality.source_detection is Detection.EXTENSION
    assert quality.resolution_detection is Detection.EXTENSION


# Radarr `Quality` enum ids referenced by `should_parse_ultrahd_from_title`,
# transcribed from src/NzbDrone.Core/Qualities/Quality.cs at the fixture's
# pinned commit (62c6addd04969f02cdaa2490c7608e792ecfa9de; unchanged since ca451608).
_RADARR_QUALITY_IDS: dict[int, tuple[Source, Resolution]] = {
    16: (Source.TV, Resolution.R2160),
    18: (Source.WEBDL, Resolution.R2160),
    19: (Source.BLURAY, Resolution.R2160),
}


def _ultrahd_quality_id(case: Case) -> None:
    title, quality_id = case["title"], case["version"]
    source, resolution = _RADARR_QUALITY_IDS[quality_id]
    quality = sp.parse_quality(title)
    assert quality.source is source
    assert quality.resolution is resolution


# --- adapter factories: language ----------------------------------------------


def _languages(
    *expected: Language,
    contain: bool = False,
    absent: tuple[Language, ...] = (),
) -> Adapter:
    want = frozenset(expected)
    forbidden = frozenset(absent)

    def adapter(case: Case) -> None:
        title = case["postTitle"]
        got = frozenset(sp.parse_languages(title))
        if contain:
            assert want <= got
        else:
            assert got == want
        assert not got & forbidden

    return adapter


def _expected_language(case: Case) -> None:
    title = case["postTitle"]
    want = Language(case["expectedLanguage"].lower())
    assert frozenset(sp.parse_languages(title)) == {want}


def _subtitle_language(expected: Language | None) -> Adapter:
    def adapter(case: Case) -> None:
        file_name = case["fileName"]
        assert sp.parse_subtitle_language(file_name) is expected
        # These cases are upstream's ``ParseSubtitleLanguage`` fixture, which
        # ``parse_basic_subtitle`` ports; it is total, so "none" is UNKNOWN.
        basic = sp.parse_basic_subtitle(file_name).language
        assert basic is (Language.UNKNOWN if expected is None else expected)

    return adapter


def _subtitle_title_and_tags(case: Case) -> None:
    title = case["postTitle"]
    want_tags = frozenset(case["expectedTags"])
    want_title = case["expectedTitle"]
    want_language = Language(case["expectedLanguage"].lower())
    info = sp.parse_subtitle_info(title)
    assert info is not None
    assert frozenset(info.tags) == want_tags
    assert info.title == want_title
    assert info.language is want_language


def _subtitle_false_title(case: Case) -> None:
    title = case["postTitle"]
    info = sp.parse_subtitle_info(title)
    assert info is not None
    assert info.language is Language.UNKNOWN
    assert frozenset(info.tags) == frozenset()
    assert info.title is None


def _iso(expected: Language | None) -> Adapter:
    def adapter(case: Case) -> None:
        code = case["isoCode"]
        assert Language.from_iso639(code) is expected

    return adapter


def _iso_not_portuguese(case: Case) -> None:
    code = case["isoCode"]
    assert Language.from_iso639(code) is not Language.PORTUGUESE


# --- adapter factories: episodes / absolute ------------------------------------


def _single_episode(case: Case) -> None:
    season, number = case["seasonNumber"], case["episodeNumber"]
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert _first(episodes.seasons) == season
    assert _first(episodes.numbers) == number


def _decimal_special_episode(case: Case) -> None:
    _single_episode(case)
    release = _parsed(case)
    episodes = _episodes_of(release)
    assert episodes.absolute_numbers == ()
    assert episodes.special_absolute_numbers == ()
    assert episodes.is_special


def _split_episode(case: Case) -> None:
    _single_episode(case)
    release = _parsed(case)
    assert _episodes_of(release).is_split_episode


def _multi_episode(case: Case) -> None:
    season, numbers = case["season"], tuple(case["episodes"])
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert _first(episodes.seasons) == season
    assert episodes.numbers == numbers


def _season_pack(*, full: bool = True, extra: bool = False) -> Adapter:
    def adapter(case: Case) -> None:
        season = case["season"]
        release = _parsed(case)
        _check_title(release, case)
        episodes = _episodes_of(release)
        assert episodes.seasons == (season,)
        assert episodes.numbers == ()
        if full:
            assert episodes.is_full_season
        if extra:
            assert episodes.is_season_extra

    return adapter


def _partial_season(case: Case) -> None:
    season, part = case["season"], case["seasonPart"]
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert episodes.seasons == (season,)
    assert episodes.season_part == part


def _single_season(case: Case) -> None:
    season = case["season"]
    release = _parsed(case)
    assert _episodes_of(release).seasons == (season,)


def _multi_season(case: Case) -> None:
    expected_seasons = tuple(case["expectedSeasons"])
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert episodes.seasons == expected_seasons


def _daily(case: Case) -> None:
    air_date = date(case["year"], case["month"], case["day"])
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert episodes.air_date == air_date
    if "part" in case:
        assert episodes.daily_part == case["part"]


def _daily_rejected(case: Case) -> None:
    assert sp.parse(case["title"]) is None


def _local_today() -> date:
    # Upstream's bodies count from the local ``DateTime.Now``.
    return datetime.now().astimezone().date()


def _daily_ahead(air_date: date, title: str) -> None:
    release = sp.parse(title)
    assert release is not None, f"parse() returned None for {title!r}"
    assert _episodes_of(release).air_date == air_date


def _daily_two_days_ahead(case: Case) -> None:
    # The C# body fills the ``{year}``/``{month}``/``{day}`` placeholders with
    # the date two days from now; the harness does the same.
    template = case["title"]
    air_date = _local_today() + timedelta(days=2)
    title = (
        template.replace("{year}", f"{air_date.year}")
        .replace("{month}", f"{air_date.month:02}")
        .replace("{day}", f"{air_date.day:02}")
    )
    _daily_ahead(air_date, title)


def _daily_days_ahead(case: Case) -> None:
    air_date = _local_today() + timedelta(days=case["days"])
    _daily_ahead(air_date, f"A.Talk.Show.{air_date:%Y.%m.%d}.1080p.WEB-DL.H264-Sonarr")


def _daily_ambiguous(case: Case) -> None:
    release = sp.parse(case["postTitle"])
    assert release is None or release.episodes is None or release.episodes.air_date is None


def _mini_series(case: Case) -> None:
    number = case["episodeNumber"]
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert _first(episodes.seasons) == 1
    assert episodes.numbers == (number,)


def _korean_daily_episode(case: Case) -> None:
    number = case["episodeNumber"]
    air_date = date.fromisoformat(case["airdate"])
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert episodes.numbers == (number,)
    assert episodes.air_date == air_date


def _absolute(case: Case) -> None:
    absolute = case["absoluteEpisodeNumber"]
    season, number = case["seasonNumber"], case["episodeNumber"]
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert episodes.absolute_numbers == (absolute,)
    assert _first(episodes.seasons) == season
    assert _first(episodes.numbers) == number


def _absolute_special(case: Case) -> None:
    # absoluteEpisodeNumber: 0 is the upstream sentinel for "special with no
    # absolute number" — maps to an empty tuple, never to (0,).
    absolute = case["absoluteEpisodeNumber"]
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert episodes.is_special
    assert episodes.absolute_numbers == ((absolute,) if absolute else ())


def _absolute_multi(case: Case) -> None:
    first, last = case["firstAbsoluteEpisodeNumber"], case["lastAbsoluteEpisodeNumber"]
    release = _parsed(case)
    _check_title(release, case)
    numbers = _episodes_of(release).absolute_numbers
    assert len(numbers) >= 2
    assert numbers[0] == first
    assert numbers[-1] == last


def _absolute_simple(input_key: str = "postTitle") -> Adapter:
    def adapter(case: Case) -> None:
        absolute = case["absoluteEpisodeNumber"]
        release = _parsed(case, input_key)
        _check_title(release, case)
        assert _episodes_of(release).absolute_numbers == (absolute,)

    return adapter


def _recap_numbering(case: Case) -> None:
    special = case["specialEpisodeNumber"]
    release = _parsed(case)
    _check_title(release, case)
    assert _episodes_of(release).special_absolute_numbers == (special,)


def _absolute_then_standard(case: Case) -> None:
    special = case["specialEpisodeNumber"]
    season, number = case["seasonNumber"], case["episodeNumber"]
    release = _parsed(case, "releaseName")
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert episodes.special_absolute_numbers == (special,)
    assert _first(episodes.seasons) == season
    assert _first(episodes.numbers) == number


def _anime_season_pack(case: Case) -> None:
    season = case["seasonNumber"]
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert episodes.seasons == (season,)
    assert episodes.is_full_season


def _chinese_anime(case: Case) -> None:
    absolute = case["absoluteEpisodeNumber"]
    subgroup = case.get("subgroup")
    release = _parsed(case)
    _check_title(release, case)
    assert _episodes_of(release).absolute_numbers == (absolute,)
    if subgroup is not None:
        assert release.release_group == subgroup


def _chinese_anime_multi(case: Case) -> None:
    numbers = tuple(case["absoluteEpisodeNumbers"])
    subgroup = case["subgroup"]
    release = _parsed(case)
    _check_title(release, case)
    assert _episodes_of(release).absolute_numbers == numbers
    assert release.release_group == subgroup


def _unicode_full_season(case: Case) -> None:
    season, group = case["season"], case["releaseGroup"]
    release = _parsed(case)
    _check_title(release, case)
    episodes = _episodes_of(release)
    assert episodes.seasons == (season,)
    assert episodes.is_full_season
    assert release.release_group == group


def _unicode_multi_episode(case: Case) -> None:
    group = case["releaseGroup"]
    _multi_episode(case)
    assert _parsed(case).release_group == group


def _anime_group_and_hash(case: Case) -> None:
    # ADR-0003: upstream pins ``hash: ''`` for "no hash"; our field is None.
    subgroup, release_hash = case.get("subGroup"), case["hash"] or None
    release = _parsed(case)
    assert release.release_hash == release_hash
    if subgroup is not None:
        assert release.release_group == subgroup


# --- adapter factories: movie / title -------------------------------------------


def _movie_title(case: Case) -> None:
    title = case["title"]
    release = _parsed(case)
    assert release.title == title


def _anime_movie(case: Case) -> None:
    title, group = case["title"], case["releaseGroup"]
    year = case.get("year")
    release = _parsed(case)
    assert release.title == title
    assert release.release_group == group
    if year is not None:
        assert release.year == year


def _german_movie(case: Case) -> None:
    # ADR-0003: upstream's C# scalars are total (0/"" mean "absent"); our
    # optional fields say None. The translation happens here, at the boundary.
    title, year = case["title"], case["year"] or None
    edition = case["edition"] or None
    release = _parsed(case)
    assert release.title == title
    assert release.year == year
    assert release.edition == edition


def _alternative_titles(case: Case) -> None:
    titles = tuple(case["parsedTitles"])
    release = _parsed(case)
    assert release.all_titles == titles


def _multiple_series_titles(case: Case) -> None:
    # Extractor artifact: the second expected title landed in the unnamed
    # positional slot arg2 (upstream method has more params than the fixture
    # recorded names for).
    want = {case["titles"], case["arg2"]}
    release = _parsed(case)
    assert want <= set(release.all_titles)


def _accented_episode(case: Case) -> None:
    # Group params were not recovered by the extractor; positional layout is
    # arg0=postTitle, arg1=title, arg2=season, arg3=episodes, arg4=count.
    title = case["arg1"]
    release = _parsed(case, "arg0")
    assert release.title == title
    if "arg2" in case:
        episodes = _episodes_of(release)
        assert _first(episodes.seasons) == case["arg2"]
        assert episodes.numbers == tuple(case["arg3"])


def _movie_year(case: Case) -> None:
    year = case["year"]
    assert _parsed(case).year == year


def _tmdb_id(case: Case) -> None:
    tmdb_id = case["tmdbId"]
    assert _parsed(case).tmdb_id == tmdb_id


def _imdb_id(case: Case) -> None:
    imdb_id = case["imdb"]
    assert _parsed(case).imdb_id == imdb_id


def _normalize_imdb(case: Case) -> None:
    raw, normalized = case["imdbid"], case["normalized"]
    assert sp.normalize_imdb_id(raw) == normalized


def _hardcoded_subs(case: Case) -> None:
    sub = case["sub"]
    assert _parsed(case).hardcoded_subs == sub


def _edition(case: Case) -> None:
    edition = case["edition"]
    assert _parsed(case).edition == edition


def _no_edition(case: Case) -> None:
    assert _parsed(case).edition is None


def _series_title_info(case: Case) -> None:
    without_year = case["titleWithoutYear"]
    year = case.get("year")
    release = _parsed(case)
    assert release.title_without_year == without_year
    assert release.year == year


def _normalized_series_name(case: Case) -> None:
    # ADR-0004: the group asserts upstream's ``ParseSeriesName``, whose
    # assertion cleans the expected side too
    # (``result.Should().Be(title.CleanSeriesTitle())``). For 16 of 17 cases
    # that is the identity; it is what repairs the pre-cleaned ``series 911``
    # literal the extractor recorded.
    expected = sp.normalize_title(case["title"])
    assert sp.parse_series_name(case["postTitle"]) == expected


def _cleaned_title(case: Case) -> None:
    title = case["title"]
    release = _parsed(case)
    assert release.title == title


# --- adapter factories: release group, normalization, crap ----------------------


def _release_group(case: Case) -> None:
    expected = case.get("expected")
    title = case["title"]
    assert sp.parse_release_group(title) == expected


def _normalize(input_key: str, expected_key: str) -> Adapter:
    def adapter(case: Case) -> None:
        raw, expected = case[input_key], case[expected_key]
        assert sp.normalize_title(raw) == expected

    return adapter


def _normalize_episode(case: Case) -> None:
    raw, expected = case["input"], case["expected"]
    assert sp.normalize_episode_title(raw) == expected


def _normalize_common_word_middle(case: Case) -> None:
    word = case["word"]
    for template in ("word.{0}.word", "word {0} word", "word-{0}-word"):
        dirty = template.format(word)
        assert sp.normalize_title(dirty) == "wordword"


def _normalize_common_word_end(case: Case) -> None:
    word = case["word"]
    expected = "wordword" + word.lower()
    for template in ("word.word.{0}", "word-word-{0}", "word-word {0}"):
        dirty = template.format(word)
        assert sp.normalize_title(dirty) == expected


def _normalize_common_word_mid_word(case: Case) -> None:
    word = case["word"]
    expected = "word" + word.lower() + "word"
    templates = (
        "word.{0}word",
        "word {0}word",
        "word-{0}word",
        "word{0}.word",
        "word{0}-word",
        "word{0}-word",
    )
    for template in templates:
        dirty = template.format(word)
        assert sp.normalize_title(dirty) == expected


def _normalize_common_word_start(case: Case) -> None:
    word = case["word"]
    expected = word + "wordword"
    for template in ("{0}.word.word", "{0}-word-word", "{0} word word"):
        dirty = template.format(word)
        assert sp.normalize_title(dirty) == expected


def _crap(input_key: str = "title") -> Adapter:
    def adapter(case: Case) -> None:
        assert sp.parse(case[input_key]) is None

    return adapter


def _no_exception(input_key: str = "title") -> Adapter:
    def adapter(case: Case) -> None:
        sp.parse(case[input_key])  # any result is fine; it must not raise

    return adapter


# --- adapters: season-title packs ---------------------------------------------------


def _season_title_reading(title: str) -> tuple[sp.ParsedRelease, sp.Episodes]:
    release = sp.parse_season_title(title)
    assert release is not None, f"parse_season_title() returned None for {title!r}"
    episodes = release.episodes
    assert episodes is not None, "expected the TV numbering facet"
    return release, episodes


def _season_title(case: Case) -> None:
    title, expected = case["releaseTitle"], case["expectedTitle"]
    release, episodes = _season_title_reading(title)
    assert release.title == expected
    assert episodes.is_full_season
    assert episodes.is_season_title
    assert episodes.seasons == ()
    assert episodes.numbers == ()
    assert episodes.absolute_numbers == ()


def _season_title_fields(case: Case) -> None:
    title = case["releaseTitle"]
    release, _episodes = _season_title_reading(title)
    # Upstream asserts only that quality and languages are present; ours are
    # total, so the check is that the reading carries the name's own facts.
    assert release.quality == sp.parse_quality(title)
    assert release.languages
    assert release.languages == sp.parse_languages(title)


def _no_season_title(case: Case) -> None:
    title = case["releaseTitle"]
    assert sp.parse_season_title(title) is None


def _not_season_title(case: Case) -> None:
    title = case["releaseTitle"]
    release = _parsed(case, "releaseTitle")
    assert release.episodes is None or not release.episodes.is_season_title, title


# --- adapter factories: path ------------------------------------------------------


def _path_parsed(case: Case, key: str = "path") -> sp.ParsedRelease:
    path = case[key]
    release = sp.parse_path(path)
    assert release is not None, f"parse_path() returned None for {path!r}"
    return release


def _path_episode(case: Case) -> None:
    season, episode = case["season"], case["episode"]
    release = _path_parsed(case)
    episodes = _episodes_of(release)
    assert _first(episodes.seasons) == season
    assert _first(episodes.numbers) == episode


def _path_multi_episode(case: Case) -> None:
    title, season = case["title"], case["season"]
    episodes_expected = tuple(case["episodes"])
    release = _path_parsed(case)
    episodes = _episodes_of(release)
    assert release.title == title
    assert _first(episodes.seasons) == season
    assert episodes.numbers == episodes_expected


def _path_release_title(case: Case) -> None:
    expected = case["releaseTitle"]
    release = _path_parsed(case)
    assert release.release_title == expected


def _batch_release_file(case: Case) -> None:
    # Two inputs: the release (folder) name and the ambiguous file inside it.
    # Upstream joins them into a path; so do we.
    title, absolute = case["title"], case["absoluteEpisodeNumber"]
    path = f"{case['releaseName']}/{case['filename']}"
    release = sp.parse_path(path)
    assert release is not None, f"parse_path() returned None for {path!r}"
    assert release.title == title
    assert _episodes_of(release).absolute_numbers == (absolute,)


# --- adapter factories: scene predicates ------------------------------------------


def _is_scene_name(expected: bool) -> Adapter:
    def adapter(case: Case) -> None:
        title = case["title"]
        assert sp.is_scene_name(title) is expected

    return adapter


def _scene_name(case: Case) -> None:
    title, expected = case["title"], case["result"]
    assert sp.parse_scene_name(title) == expected


def _possible_special_episode(expected: bool) -> Adapter:
    def adapter(case: Case) -> None:
        title = case["title"]
        assert sp.is_possible_special_episode(title) is expected

    return adapter


# --- registry -----------------------------------------------------------------
#
# Which check a group gets, and what the check expects, is data in
# ``corpus_expectations.yaml``. The tables below only name the Python that
# implements each check.

# Checks that read everything they expect from the case itself.
_CHECKS: dict[str, Adapter] = {
    "absolute": _absolute,
    "absolute_multi": _absolute_multi,
    "absolute_special": _absolute_special,
    "absolute_then_standard": _absolute_then_standard,
    "accented_episode": _accented_episode,
    "alternative_titles": _alternative_titles,
    "anime_group_and_hash": _anime_group_and_hash,
    "anime_movie": _anime_movie,
    "anime_season_pack": _anime_season_pack,
    "batch_release_file": _batch_release_file,
    "chinese_anime": _chinese_anime,
    "chinese_anime_multi": _chinese_anime_multi,
    "cleaned_title": _cleaned_title,
    "daily": _daily,
    "daily_ambiguous": _daily_ambiguous,
    "daily_days_ahead": _daily_days_ahead,
    "daily_rejected": _daily_rejected,
    "daily_two_days_ahead": _daily_two_days_ahead,
    "decimal_special_episode": _decimal_special_episode,
    "edition": _edition,
    "expected_language": _expected_language,
    "german_movie": _german_movie,
    "hardcoded_subs": _hardcoded_subs,
    "imdb_id": _imdb_id,
    "iso_not_portuguese": _iso_not_portuguese,
    "korean_daily_episode": _korean_daily_episode,
    "mini_series": _mini_series,
    "movie_title": _movie_title,
    "movie_year": _movie_year,
    "multi_episode": _multi_episode,
    "multi_season": _multi_season,
    "multiple_series_titles": _multiple_series_titles,
    "no_edition": _no_edition,
    "normalize_common_word_end": _normalize_common_word_end,
    "normalize_common_word_mid_word": _normalize_common_word_mid_word,
    "normalize_common_word_middle": _normalize_common_word_middle,
    "normalize_common_word_start": _normalize_common_word_start,
    "normalize_episode": _normalize_episode,
    "normalize_imdb": _normalize_imdb,
    "normalized_series_name": _normalized_series_name,
    "partial_season": _partial_season,
    "path_episode": _path_episode,
    "path_multi_episode": _path_multi_episode,
    "path_release_title": _path_release_title,
    "quality_from_extension": _quality_from_extension,
    "recap_numbering": _recap_numbering,
    "release_group": _release_group,
    "repack": _repack,
    "revision_real": _revision_real,
    "revision_version": _revision_version,
    "no_season_title": _no_season_title,
    "not_season_title": _not_season_title,
    "scene_name": _scene_name,
    "sd_quality": _sd_quality,
    "season_title": _season_title,
    "season_title_fields": _season_title_fields,
    "series_title_info": _series_title_info,
    "single_episode": _single_episode,
    "single_season": _single_season,
    "split_episode": _split_episode,
    "subtitle_false_title": _subtitle_false_title,
    "subtitle_title_and_tags": _subtitle_title_and_tags,
    "tmdb_id": _tmdb_id,
    "ultrahd_quality_id": _ultrahd_quality_id,
    "unicode_full_season": _unicode_full_season,
    "unicode_multi_episode": _unicode_multi_episode,
}

# Checks that take what the upstream method name or body states.
_PARAMETERIZED_CHECKS: dict[str, Callable[..., Adapter]] = {
    "absolute_simple": _absolute_simple,
    "crap": _crap,
    "is_scene_name": _is_scene_name,
    "iso": _iso,
    "languages": _languages,
    "no_exception": _no_exception,
    "normalize": _normalize,
    "possible_special_episode": _possible_special_episode,
    "quality": _quality,
    "quality_detection": _quality_detection,
    "season_pack": _season_pack,
    "subtitle_language": _subtitle_language,
}

_ENUMS: dict[str, type[Enum]] = {
    cls.__name__: cls for cls in (Detection, Language, Modifier, Resolution, Source)
}


def _decode(value: Any) -> Any:
    """A YAML value as the Python one a check takes: ``Source.DVD`` names an
    enum member and a list is a tuple."""
    if isinstance(value, list):
        return tuple(_decode(item) for item in value)
    if isinstance(value, str):
        owner, _, member = value.partition(".")
        if owner in _ENUMS and member:
            return _ENUMS[owner][member]
    return value


_RULINGS = ("check", "deferred", "out_of_scope")
_ENTRY_KEYS = frozenset({*_RULINGS, "category", "expect", "options", "note"})
_DIVERGENCE_KEYS = frozenset({"project", "fixture", "group", "case", "reason"})

assert not _CHECKS.keys() & _PARAMETERIZED_CHECKS.keys(), "a check name is in both tables"


class _NoDuplicateKeys(yaml.SafeLoader):
    """A repeated key would silently replace the ruling above it."""

    @override
    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        repeated = {key for key in keys if keys.count(key) > 1}
        assert not repeated, f"duplicate keys in corpus expectations: {sorted(map(str, repeated))}"
        return super().construct_mapping(node, deep)


def _spec(entry: Mapping[str, Any]) -> GroupSpec:
    """One entry as a group spec. A mistyped entry fails here: an ignored key
    would leave a check with nothing to compare, which passes every case."""
    unknown = entry.keys() - _ENTRY_KEYS
    assert not unknown, f"unknown keys {sorted(unknown)} in {dict(entry)}"
    stated = [key for key in _RULINGS if key in entry]
    assert len(stated) == 1, f"exactly one of {_RULINGS} is required: {dict(entry)}"
    ruling = entry[stated[0]]
    assert isinstance(ruling, str) and ruling, f"empty {stated[0]}: {dict(entry)}"
    if stated[0] != "check":
        assert entry.keys() <= {stated[0], "note"}, f"a ruling takes no check keys: {dict(entry)}"
        return Deferred(ruling) if stated[0] == "deferred" else OutOfScope(ruling)
    assert "category" in entry, f"a check needs a category: {dict(entry)}"
    if ruling in _CHECKS:
        assert "expect" not in entry and "options" not in entry, f"{ruling} takes no expectation"
        return Mapped(entry["category"], _CHECKS[ruling])
    assert ruling in _PARAMETERIZED_CHECKS, f"unknown check {ruling!r}"
    expect = _decode(entry.get("expect", []))
    options = {key: _decode(value) for key, value in entry.get("options", {}).items()}
    return Mapped(entry["category"], _PARAMETERIZED_CHECKS[ruling](*expect, **options))


def _divergence(
    entry: Mapping[str, Any], known: Mapping[tuple[GroupKey, int], KnownDivergence]
) -> tuple[tuple[GroupKey, int], KnownDivergence]:
    """One divergent case. A mistyped or repeated entry fails here: it would
    otherwise excuse the wrong case, or none."""
    assert entry.keys() == _DIVERGENCE_KEYS, f"a divergence states {sorted(_DIVERGENCE_KEYS)}"
    assert isinstance(entry["reason"], str) and entry["reason"], f"empty reason: {dict(entry)}"
    key = ((entry["project"], entry["fixture"], entry["group"]), entry["case"])
    assert key not in known, f"divergence stated twice: {key}"
    return key, KnownDivergence(entry["reason"])


def _load() -> None:
    document = yaml.load(EXPECTATIONS_FILE.read_text(encoding="utf-8"), _NoDuplicateKeys)
    for project, fixtures in document["groups"].items():
        for fixture, groups in fixtures.items():
            for group, entry in groups.items():
                REGISTRY[(project, fixture, group)] = _spec(entry)
    for divergence in document["divergent_cases"]:
        key, known = _divergence(divergence, DIVERGENT_CASES)
        DIVERGENT_CASES[key] = known


_load()
