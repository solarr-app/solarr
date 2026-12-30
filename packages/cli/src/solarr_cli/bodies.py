"""One invocation as the SDK's request bodies, validated only as far as its own syntax.

The host owns what a title, a profile or a format may be, so it answers for those. The
host's offline commands read these same bodies, so a flag means one thing on both paths.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime

from solarr_sdk.models import (
    AliasBody,
    DetailsBody,
    EditionBody,
    EpisodeBody,
    FormatBody,
    MovieBody,
    ProfileBody,
    ProfileBodyFormatScores,
    SceneNumberBody,
    SeriesBody,
    SpecificationBody,
    SpecificationBodyParameters,
)
from solarr_sdk.types import UNSET, Unset

from solarr_cli.arguments import (
    argument,
    episode_key,
    optional_int,
    optional_string,
    parse_instant,
    required_string,
    strings,
)

#: The host's ``SpecificationKind`` values, offered before a request is made.
SPECIFICATION_KINDS = (
    "release-title",
    "release-group",
    "edition",
    "language",
    "source",
    "resolution",
    "quality-modifier",
    "size",
    "subtitle-language",
)


def _utc(value: str) -> datetime:
    """One stated instant in UTC, since the API's date-time has no sub-minute offsets."""

    try:
        return parse_instant(value).astimezone(UTC)
    except OverflowError:
        raise ValueError(f"invalid timestamp {value!r}; expected ISO 8601") from None


def details_body(arguments: argparse.Namespace) -> DetailsBody:
    added = optional_string(arguments, "added")
    return DetailsBody(
        path=optional_string(arguments, "path"),
        monitored=argument(arguments, "unmonitored") is not True,
        added=_utc(added) if added is not None else None,
        root_folder=optional_string(arguments, "root_folder"),
    )


def movie_body(arguments: argparse.Namespace) -> MovieBody:
    key = required_string(arguments, "key")
    editions = [EditionBody(key="default", aliases=[], is_default=True)]
    aliases_by_key: dict[str, list[str]] = defaultdict(list)
    for specification in strings(arguments, "edition"):
        edition_key, separator, alias = specification.partition("=")
        if not separator or not edition_key.strip() or not alias.strip():
            raise ValueError(f"invalid edition {specification!r}; expected KEY=ALIAS")
        aliases_by_key[edition_key].append(alias)
    editions.extend(
        EditionBody(key=edition_key, aliases=aliases, is_default=False)
        for edition_key, aliases in aliases_by_key.items()
    )
    # No minimum availability: there is no flag for it, and omitted keeps the stored one.
    return MovieBody(
        key=key,
        title=required_string(arguments, "title"),
        aliases=list(strings(arguments, "alias")),
        year=optional_int(arguments, "year"),
        editions=editions,
        tmdb_id=optional_int(arguments, "tmdb_id"),
        imdb_id=optional_string(arguments, "imdb_id"),
        details=details_body(arguments),
    )


def title_alias(specification: str) -> AliasBody:
    """``TITLE``, ``SEASON=TITLE``, or ``SEASON:SCENE=TITLE`` where releases say SCENE."""

    scope, separator, title = specification.partition("=")
    if not separator:
        return AliasBody(title=specification, season=None, scene_season=None)
    season, scened, scene = scope.partition(":")
    if not season.isdecimal() or (scened and not scene.isdecimal()) or not title.strip():
        raise ValueError(f"invalid alias {specification!r}; expected [SEASON[:SCENE]=]TITLE")
    return AliasBody(title=title, season=int(season), scene_season=int(scene) if scened else None)


def scene_number(specification: str) -> SceneNumberBody:
    """``EPISODE=SEASONxNUMBER``, ``EPISODE=@ABSOLUTE`` or both (``s01e14=2x1@14``).

    ``SEASONxNUMBER`` is how upstream logs a scene number. The host decides
    whether the episode exists; this reads only the syntax. The numbering
    holds no ``=``, so an episode key may.
    """

    episode, separator, numbering = specification.rpartition("=")
    pair, at, absolute = numbering.partition("@")
    season, cross, number = pair.partition("x")
    valid = (
        bool(separator and episode.strip())
        and (bool(pair) or bool(at))
        and (not pair or (bool(cross) and season.isdecimal() and number.isdecimal()))
        and (not at or absolute.isdecimal())
    )
    if not valid:
        raise ValueError(
            f"invalid scene number {specification!r}; expected EPISODE=SEASONxNUMBER, "
            "EPISODE=@ABSOLUTE or EPISODE=SEASONxNUMBER@ABSOLUTE"
        )
    return SceneNumberBody(
        episode=episode.strip(),
        season=int(season) if pair else None,
        number=int(number) if pair else None,
        absolute=int(absolute) if at else None,
    )


def _episode_attributes(
    arguments: argparse.Namespace, name: str, metavar: str
) -> dict[str, list[str]]:
    """Collect ``S01E02=VALUE`` flags under the episode key they address.

    A list per episode rather than one value, because an episode legitimately
    carries several absolute locators; the single-valued attributes reject a
    repeat rather than letting the last one silently win.
    """

    collected: dict[str, list[str]] = defaultdict(list)
    for entry in strings(arguments, name):
        locator, separator, value = entry.partition("=")
        if not separator or not value.strip():
            raise ValueError(f"invalid {name.replace('_', '-')} {entry!r}; expected {metavar}")
        collected[episode_key(locator)].append(value.strip())
    return collected


def _sole(values: Sequence[str], name: str, item_key: str) -> str:
    if len(values) > 1:
        raise ValueError(f"{name} is stated more than once for {item_key}")
    return values[0]


class _EpisodeLocators:
    """What each ``--episode-*`` flag said, addressed by episode key."""

    def __init__(self, arguments: argparse.Namespace) -> None:
        self._air_dates = _episode_attributes(arguments, "episode_air_date", "S01E02=YYYY-MM-DD")
        self._absolutes = _episode_attributes(arguments, "episode_absolute", "S01E02=NUMBER")
        self._specials = _episode_attributes(arguments, "episode_special_absolute", "S01E02=NUMBER")
        self._parts = _episode_attributes(arguments, "episode_daily_part", "S01E02=PART")

    def body(self, item_key: str, *, monitored: bool | Unset) -> EpisodeBody:
        return EpisodeBody(
            key=item_key,
            season=int(item_key[1 : item_key.index("e")]),
            number=int(item_key[item_key.index("e") + 1 :]),
            air_date=self._air_date(item_key),
            absolute_numbers=list(
                self._numbers(self._absolutes.get(item_key, ()), "absolute number", item_key)
            ),
            special_absolute_numbers=list(
                self._fractions(self._specials.get(item_key, ()), item_key)
            ),
            daily_part=self._daily_part(item_key),
            monitored=monitored,
        )

    def _air_date(self, item_key: str) -> date | None:
        stated = self._air_dates.get(item_key, ())
        if not stated:
            return None
        value = _sole(stated, "air date", item_key)
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValueError(f"invalid air date {value!r}; expected YYYY-MM-DD") from None

    def _daily_part(self, item_key: str) -> int:
        stated = self._parts.get(item_key, ())
        if not stated:
            return 0
        return self._numbers((_sole(stated, "daily part", item_key),), "daily part", item_key)[0]

    @staticmethod
    def _numbers(values: Sequence[str], name: str, item_key: str) -> tuple[int, ...]:
        try:
            return tuple(int(value) for value in values)
        except ValueError:
            raise ValueError(f"{name} for {item_key} must be a whole number") from None

    @staticmethod
    def _fractions(values: Sequence[str], item_key: str) -> tuple[float, ...]:
        try:
            return tuple(float(value) for value in values)
        except ValueError:
            raise ValueError(f"special absolute number for {item_key} must be a number") from None


def unmonitored_episodes(arguments: argparse.Namespace) -> frozenset[str]:
    return frozenset(episode_key(value) for value in strings(arguments, "unmonitored_episode"))


def series_body(arguments: argparse.Namespace) -> SeriesBody:
    key = required_string(arguments, "key")
    locators = _EpisodeLocators(arguments)
    unmonitored = unmonitored_episodes(arguments)
    # Only what was stated: unsaid, the host monitors a new episode and leaves a stored one.
    episodes = [
        locators.body(item_key, monitored=False if item_key in unmonitored else UNSET)
        for item_key in (episode_key(entry) for entry in strings(arguments, "episode"))
    ]
    return SeriesBody(
        key=key,
        title=required_string(arguments, "title"),
        aliases=[title_alias(alias) for alias in strings(arguments, "alias")],
        episodes=episodes,
        # Unsaid, an update keeps the numbering the series has.
        preferred_shape=optional_string(arguments, "preferred_shape") or UNSET,
        tvdb_id=optional_int(arguments, "tvdb_id"),
        tmdb_id=optional_int(arguments, "tmdb_id"),
        imdb_id=optional_string(arguments, "imdb_id"),
        details=details_body(arguments),
    )


def profile_body(arguments: argparse.Namespace) -> ProfileBody:
    groups: list[list[str]] = []
    for specification in strings(arguments, "group"):
        definition_ids = [part.strip() for part in specification.split(",") if part.strip()]
        if not definition_ids:
            raise ValueError(f"invalid group {specification!r}; expected ID[,ID...]")
        groups.append(definition_ids)
    scores: dict[str, int] = {}
    for entry in strings(arguments, "score"):
        format_key, separator, points = entry.partition("=")
        if not separator or not format_key.strip():
            raise ValueError(f"invalid score {entry!r}; expected FORMAT=POINTS")
        try:
            scores[format_key.strip()] = int(points)
        except ValueError:
            raise ValueError(f"score for {format_key.strip()!r} must be an integer") from None
    minimum = argument(arguments, "min_score")
    cutoff_score = argument(arguments, "cutoff_score")
    domain = optional_string(arguments, "domain")
    return ProfileBody(
        key=required_string(arguments, "key"),
        name=required_string(arguments, "name"),
        groups=groups,
        domain=UNSET if domain is None else domain,
        language=optional_string(arguments, "language"),
        format_scores=ProfileBodyFormatScores.from_dict(scores),
        min_format_score=minimum if isinstance(minimum, int) else 0,
        cutoff=optional_string(arguments, "cutoff"),
        cutoff_format_score=cutoff_score if isinstance(cutoff_score, int) else 0,
        upgrade_allowed=argument(arguments, "no_upgrades") is not True,
    )


def _specification(text: str) -> SpecificationBody:
    """Parse ``KIND,key=value[,negate][,required]``.

    The kind leads and the modifiers are bare words, so a parameter can never
    be mistaken for a modifier or the other way round.
    """

    parts = [part.strip() for part in text.split(",") if part.strip()]
    if not parts:
        raise ValueError("specification must name a kind")
    if parts[0] not in SPECIFICATION_KINDS:
        raise ValueError(f"unknown specification kind: {parts[0]!r}")
    parameters: dict[str, str] = {}
    negate = False
    required = False
    for part in parts[1:]:
        if part == "negate":
            negate = True
            continue
        if part == "required":
            required = True
            continue
        name, separator, value = part.partition("=")
        if not separator or not name.strip():
            raise ValueError(f"invalid specification term {part!r}; expected key=value")
        parameters[name.strip()] = value
    return SpecificationBody(
        kind=parts[0],
        parameters=SpecificationBodyParameters.from_dict(parameters),
        negate=negate,
        required=required,
    )


def format_body(arguments: argparse.Namespace) -> FormatBody:
    return FormatBody(
        key=required_string(arguments, "key"),
        name=required_string(arguments, "name"),
        specifications=[_specification(entry) for entry in strings(arguments, "specification")],
        enabled=argument(arguments, "disabled") is not True,
        # Left out, an update keeps the format's kinds rather than widening it.
        media_kinds=list(strings(arguments, "media_kind")) or UNSET,
    )
