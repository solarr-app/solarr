"""Configurable series, season, and episode naming (ADR-0050)."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import PurePosixPath

from solarr_parser import InterpretationShape
from solarr_plugin_api import MetadataResult

from ._naming import (
    CLEANING_FIELDS,
    FILE_TOKENS,
    SAMPLE_MEDIA,
    Cleaning,
    FileFacts,
    NamingExample,
    NamingField,
    TokenRule,
    Value,
    check_fields,
    clean_title,
    clean_title_the,
    clean_value,
    cleaning_of,
    file_values,
    media_values,
    metadata_identifiers,
    number_value,
    quality_values,
    render_segment,
    render_template,
    text_value,
    title_first_character,
    title_the,
    title_year,
)
from ._tv_records import SPECIALS_SEASON, EpisodeRecord, TvRecord, record_identifiers
from .claims import LibraryTarget, MediaItem

SERIES_FOLDER = "series_folder"
SEASON_FOLDER = "season_folder"
SPECIALS_FOLDER = "specials_folder"
STANDARD_EPISODE = "standard_episode"
DAILY_EPISODE = "daily_episode"
ANIME_EPISODE = "anime_episode"
MULTI_EPISODE_STYLE = "multi_episode_style"

#: Upstream's ``MultiEpisodeStyle`` members, in its numbering order.
MULTI_EPISODE_STYLES = ("extend", "duplicate", "repeat", "scene", "range", "prefixed_range")

_TITLE_TOKENS = (
    TokenRule("Series Title"),
    TokenRule("Series CleanTitle"),
    TokenRule("Series TitleThe"),
    TokenRule("Series CleanTitleThe"),
    TokenRule("Series TitleFirstCharacter"),
)
_ID_TOKENS = (TokenRule("TvdbId"), TokenRule("TmdbId"), TokenRule("ImdbId"))
_YEAR_TOKENS = (
    TokenRule("Series Year"),
    TokenRule("Series TitleYear"),
    TokenRule("Series CleanTitleYear"),
    TokenRule("Series TitleTheYear"),
    TokenRule("Series CleanTitleTheYear"),
)
_SERIES_FOLDER_TOKENS = (*_TITLE_TOKENS, *_YEAR_TOKENS, *_ID_TOKENS)
_SEASON_FOLDER_TOKENS = (
    *_TITLE_TOKENS,
    *_YEAR_TOKENS,
    *_ID_TOKENS,
    TokenRule("season", numeric=True),
)
_EPISODE_TOKENS = (
    *_SEASON_FOLDER_TOKENS,
    TokenRule("episode", numeric=True),
    TokenRule("absolute", numeric=True),
    TokenRule("Air Date"),
    TokenRule("Episode Title"),
    TokenRule("Episode CleanTitle"),
    *FILE_TOKENS,
)
_EPISODE_TITLE_TOKENS = ("Episode Title", "Episode CleanTitle")
_TITLE_KEYS = frozenset(
    {
        "seriestitle",
        "seriescleantitle",
        "seriestitlethe",
        "seriescleantitlethe",
        "seriestitleyear",
        "seriescleantitleyear",
        "seriestitletheyear",
        "seriescleantitletheyear",
    }
)
_NUMBERED = frozenset({"season", "episode"})
_DEFAULT_EPISODE = "{Series Title} - S{season:00}E{episode:00}"

_SEASON_EPISODE = re.compile(
    r"(?P<before>(?<=\})[- ._]+?)?"
    r"(?P<pattern>s?\{season(?::0+)?\}(?P<joiner>[- ._]?[ex])(?P<episode>\{episode(?::0+)?\}))"
    r"(?P<after>[- ._]+?(?=\{))?",
    re.IGNORECASE,
)
_ABSOLUTE_PATTERN = re.compile(
    r"(?P<before>(?<=\})[- ._]+?)?(?P<pattern>\{absolute(?::0+)?\})(?P<after>[- ._]+?(?=\{))?",
    re.IGNORECASE,
)
_EPISODE_NUMBER = re.compile(r"\{episode(?::(?P<format>0+))?\}", re.IGNORECASE)
_ABSOLUTE_NUMBER = re.compile(r"\{absolute(?::(?P<format>0+))?\}", re.IGNORECASE)
_SEASON_NUMBER = re.compile(r"\{season(?::(?P<format>0+))?\}", re.IGNORECASE)

_MULTI_PART = re.compile(r"(?:\:?\s?(?:\(\d+\)|(Part|Pt\.?)\s?\d+))$", re.IGNORECASE)
_TITLE_TRIM = " .?"
_MAX_SEGMENT_BYTES = 255
_EXTENSION_ALLOWANCE = len(".m2ts")
_ELLIPSIS = "\ue000"
_TITLE_MARK = "\ue001"


def _padded(value: int, width: str | None) -> str:
    return f"{value:0{len(width) if width else 1}d}"


def _numbered(pattern: str, regex: re.Pattern[str], value: int) -> str:
    return regex.sub(lambda match: _padded(value, match.group("format")), pattern)


def _series_values(title: str, identifiers: Mapping[str, str]) -> dict[str, Value]:
    return {
        "Series Title": text_value(title),
        "Series CleanTitle": text_value(clean_title(title)),
        "Series TitleThe": text_value(title_the(title)),
        "Series CleanTitleThe": text_value(clean_title_the(title)),
        "Series TitleFirstCharacter": text_value(title_first_character(title_the(title))),
        "TvdbId": text_value(identifiers.get("tvdb")),
        "TmdbId": text_value(identifiers.get("tmdb")),
        "ImdbId": text_value(identifiers.get("imdb")),
    }


def _year_values(title: str, year: int | None) -> dict[str, Value]:
    return {
        "Series Year": text_value(None if year is None else str(year)),
        "Series TitleYear": text_value(title_year(title, year)),
        "Series CleanTitleYear": text_value(clean_title(title_year(title, year))),
        "Series TitleTheYear": text_value(title_year(title_the(title), year)),
        "Series CleanTitleTheYear": text_value(
            f"{clean_title_the(title)} {year}" if year else clean_title_the(title)
        ),
    }


def _episode_titles(episodes: tuple[EpisodeRecord, ...]) -> list[str]:
    if len(episodes) == 1:
        return [episodes[0].title.rstrip(_TITLE_TRIM)]
    trimmed = [episode.title.rstrip(_TITLE_TRIM) for episode in episodes]
    titles = list(dict.fromkeys(_MULTI_PART.sub("", title).strip() for title in trimmed))
    if all(not title.strip() for title in titles):
        titles = list(dict.fromkeys(trimmed))
    return titles


def _byte_length(text: str) -> int:
    return len(text.encode())


def _joined_titles(titles: list[str], separator: str, max_length: int) -> str:
    joined = f" {separator} ".join(titles)
    if _byte_length(joined) <= max_length:
        return joined
    first = titles[0]
    if len(titles) >= 2 and _byte_length(first) + _byte_length(titles[-1]) + 3 <= max_length:
        return f"{first.rstrip(' .')}{_ELLIPSIS}{titles[-1]}"
    if len(titles) > 1 and _byte_length(first) + 3 <= max_length:
        return f"{first.rstrip(' .')}{_ELLIPSIS}"
    if len(titles) == 1 and _byte_length(first) <= max_length:
        return first
    cut = first.encode()[: max(0, max_length - 3)].decode(errors="ignore")
    return f"{cut.rstrip(' .')}{_ELLIPSIS}"


def _episode_title_values(
    template: str,
    values: Mapping[str, Value],
    episodes: tuple[EpisodeRecord, ...],
    cleaning: Cleaning,
) -> dict[str, Value]:
    marked = {name: text_value(_TITLE_MARK) for name in _EPISODE_TITLE_TOKENS}
    without = render_template(template, {**values, **marked}, cleaning)
    used = _byte_length(without) - without.count(_TITLE_MARK) * _byte_length(_TITLE_MARK)
    room = _MAX_SEGMENT_BYTES - _EXTENSION_ALLOWANCE - used
    titles = _episode_titles(episodes)
    return {
        "Episode Title": text_value(
            _joined_titles([clean_value(title, cleaning) for title in titles], "+", room)
        ),
        "Episode CleanTitle": text_value(
            _joined_titles(
                [clean_value(clean_title(title), cleaning) for title in titles], "and", room
            )
        ),
    }


def _uses_absolute(record: TvRecord, episodes: tuple[EpisodeRecord, ...]) -> bool:
    return record.preferred_shape is InterpretationShape.ABSOLUTE_EPISODE and all(
        episode.absolute_numbers for episode in episodes
    )


def _episode_template(
    naming: Mapping[str, str], record: TvRecord, episodes: tuple[EpisodeRecord, ...]
) -> str:
    if _uses_absolute(record, episodes):
        return naming[ANIME_EPISODE]
    if record.preferred_shape is InterpretationShape.DATED_EPISODE and all(
        episode.air_date is not None for episode in episodes
    ):
        return naming[DAILY_EPISODE]
    return naming[STANDARD_EPISODE]


def _range(episodes: tuple[EpisodeRecord, ...]) -> tuple[EpisodeRecord, ...]:
    return episodes[:1] + episodes[-1:] if len(episodes) > 1 else episodes


def _expand_season_episodes(template: str, episodes: tuple[EpisodeRecord, ...], style: str) -> str:
    seen: set[str] = set()
    for match in _SEASON_EPISODE.finditer(template):
        pattern = match.group("pattern")
        if pattern in seen:
            continue
        seen.add(pattern)
        separator = match.group("after") or match.group("before") or ""
        joiner = match.group("joiner")
        numbered = match.group("episode")
        chosen = episodes
        if style == "duplicate":
            repeated = separator + pattern
        elif style == "repeat":
            repeated = joiner + numbered
        elif style == "scene":
            repeated = "-" + joiner + numbered
        elif style == "range":
            repeated = "-" + numbered
            chosen = _range(episodes)
        elif style == "prefixed_range":
            repeated = "-" + joiner + numbered
            chosen = _range(episodes)
        else:
            repeated = "-" + numbered
        rendered = "".join(
            _numbered(pattern if index == 0 else repeated, _EPISODE_NUMBER, episode.number)
            for index, episode in enumerate(chosen)
        )
        template = template.replace(pattern, _numbered(rendered, _SEASON_NUMBER, chosen[0].season))
    return template


def _expand_absolutes(
    template: str, episodes: tuple[EpisodeRecord, ...], style: str, *, rendered: bool
) -> str:
    seen: set[str] = set()
    for match in _ABSOLUTE_PATTERN.finditer(template):
        pattern = match.group("pattern")
        if pattern in seen:
            continue
        seen.add(pattern)
        if not rendered:
            template = template.replace(pattern, "")
            continue
        raw = match.group("after") or match.group("before") or ""
        separator = raw if raw.strip() else "-"
        chosen = episodes
        if style == "duplicate":
            repeated = separator + pattern
        elif style == "repeat":
            repeated = (separator.strip() or " ") + pattern
        elif style in ("range", "prefixed_range"):
            repeated = "-" + pattern
            chosen = _range(episodes)
        else:
            repeated = "-" + pattern
        numbers = "".join(
            _numbered(
                pattern if index == 0 else repeated,
                _ABSOLUTE_NUMBER,
                episode.absolute_numbers[0],
            )
            for index, episode in enumerate(chosen)
        )
        template = template.replace(pattern, _numbered(numbers, _SEASON_NUMBER, chosen[0].season))
    return template


def _episode_file(
    naming: Mapping[str, str],
    record: TvRecord,
    episodes: tuple[EpisodeRecord, ...],
    season_values: Mapping[str, Value],
    file: FileFacts | None = None,
) -> str:
    style = naming[MULTI_EPISODE_STYLE]
    template = _episode_template(naming, record, episodes)
    template = _expand_season_episodes(template, episodes, style)
    template = _expand_absolutes(
        template, episodes, style, rendered=_uses_absolute(record, episodes)
    )
    first, last = episodes[0], episodes[-1]
    values = dict(season_values)
    if len(episodes) > 1:

        def episode_range(custom: str | None) -> str:
            return f"{_padded(first.number, custom)}-{_padded(last.number, custom)}"

        values["episode"] = episode_range
    else:
        values["episode"] = number_value(first.number)
    aired = first.air_date
    values["Air Date"] = text_value(
        "Unknown" if aired is None else aired.isoformat().replace("-", " ")
    )
    anime = _uses_absolute(record, episodes)
    proper = f"v{file.version}" if anime and file is not None else "Proper"
    values |= quality_values(file, proper) | file_values(file)
    values |= media_values(file, names_vvc=True)
    cleaning = cleaning_of(naming)
    values |= _episode_title_values(template, values, episodes, cleaning)
    return render_segment(template, values, cleaning).replace(_ELLIPSIS, "...")


def render_episode_layout(
    naming: Mapping[str, str],
    record: TvRecord,
    episodes: tuple[EpisodeRecord, ...],
    file: FileFacts | None = None,
) -> PurePosixPath:
    """Render the relative path for one or more episodes of a single season."""

    seasons = {episode.season for episode in episodes}
    if len(seasons) != 1:
        raise ValueError("an episode import covers exactly one season")
    season = seasons.pop()
    identifiers = record_identifiers(record)
    folder = NAMING.folder_name(naming, record.title, None, identifiers)
    season_values = _series_values(record.title, identifiers) | _year_values(
        record.title, record.year
    )
    season_values["season"] = number_value(season)
    season_template = naming[SPECIALS_FOLDER if season == SPECIALS_SEASON else SEASON_FOLDER]
    season_folder = render_segment(season_template, season_values, cleaning_of(naming))
    name = _episode_file(naming, record, episodes, season_values, file)
    return PurePosixPath(folder) / season_folder / name


_SAMPLE_TITLE = "The Séries: Part 2?"
_SAMPLE_YEAR = 2010
_SAMPLE_SUFFIX = ".mkv"


def _sample_record(key: str, shape: InterpretationShape | None, season: int) -> TvRecord:
    target = LibraryTarget("naming-sample", key)
    return TvRecord(
        target,
        _SAMPLE_TITLE,
        (),
        tuple(
            EpisodeRecord(
                MediaItem(target, f"e{number}"),
                season,
                number,
                absolute_numbers=(number,),
                air_date=date(2013, 10, 29 + number - 1),
                title=f"Episode Title ({number})",
            )
            for number in (1, 2, 3)
        ),
        preferred_shape=shape,
        tvdb_id=12345,
        tmdb_id=67890,
        imdb_id="tt7654321",
        year=_SAMPLE_YEAR,
    )


_SAMPLE_FILE = FileFacts(
    "WEBDL-1080p",
    version=2,
    release_title="The.Series.Part.2.S01E01.PROPER.1080p.WEB-DL.DDP5.1.H.264-RlsGrp",
    release_group="RlsGrp",
    custom_formats=("x264",),
    media=SAMPLE_MEDIA,
)

_SAMPLES: tuple[tuple[str, TvRecord, int, str], ...] = (
    ("episode", _sample_record("standard", None, 1), 1, STANDARD_EPISODE),
    ("multi_episode", _sample_record("standard", None, 1), 3, STANDARD_EPISODE),
    (
        "daily_episode",
        _sample_record("daily", InterpretationShape.DATED_EPISODE, 2013),
        1,
        DAILY_EPISODE,
    ),
    (
        "anime_episode",
        _sample_record("anime", InterpretationShape.ABSOLUTE_EPISODE, 1),
        1,
        ANIME_EPISODE,
    ),
    (
        "anime_multi_episode",
        _sample_record("anime", InterpretationShape.ABSOLUTE_EPISODE, 1),
        2,
        ANIME_EPISODE,
    ),
    ("special_episode", _sample_record("specials", None, SPECIALS_SEASON), 1, SPECIALS_FOLDER),
)


class TvNaming:
    """The TV module's naming scheme: upstream's series folders, formats and styles."""

    fields: tuple[NamingField, ...] = (
        NamingField(
            SERIES_FOLDER, "folder", "{Series Title}{ (Series Year)}", _SERIES_FOLDER_TOKENS
        ),
        NamingField(SEASON_FOLDER, "folder", "Season {season:00}", _SEASON_FOLDER_TOKENS),
        NamingField(SPECIALS_FOLDER, "folder", "Season {season:00}", _SEASON_FOLDER_TOKENS),
        NamingField(STANDARD_EPISODE, "file", _DEFAULT_EPISODE, _EPISODE_TOKENS),
        NamingField(DAILY_EPISODE, "file", _DEFAULT_EPISODE, _EPISODE_TOKENS),
        NamingField(ANIME_EPISODE, "file", _DEFAULT_EPISODE, _EPISODE_TOKENS),
        NamingField(MULTI_EPISODE_STYLE, "choice", "repeat", choices=MULTI_EPISODE_STYLES),
        *CLEANING_FIELDS,
    )

    def problems(self, values: Mapping[str, str]) -> dict[str, str]:
        used, problems = check_fields(self.fields, values)
        tokens = {key: frozenset(names) for key, names in used.items()}
        requirements: dict[str, tuple[Callable[[frozenset[str]], bool], str]] = {
            SERIES_FOLDER: (
                lambda names: bool(_TITLE_KEYS & names),
                "must contain the series title",
            ),
            SEASON_FOLDER: (lambda names: "season" in names, "must contain the season number"),
            STANDARD_EPISODE: (
                lambda names: _NUMBERED <= names,
                "must contain the season and episode numbers",
            ),
            DAILY_EPISODE: (
                lambda names: _NUMBERED <= names or "airdate" in names,
                "must contain the air date, or the season and episode numbers",
            ),
            ANIME_EPISODE: (
                lambda names: _NUMBERED <= names or "absolute" in names,
                "must contain the absolute number, or the season and episode numbers",
            ),
        }
        for key, (satisfied, message) in requirements.items():
            if key in tokens and not satisfied(tokens[key]):
                problems[key] = message
        if problems:
            return problems
        try:
            self.folder_name(values, _SAMPLE_TITLE, _SAMPLE_YEAR, {})
        except ValueError as error:
            problems[SERIES_FOLDER] = str(error)
        for _key, record, count, field in _SAMPLES:
            try:
                self._example(values, record, count)
            except ValueError as error:
                problems.setdefault(field, str(error))
        return problems

    def examples(self, values: Mapping[str, str]) -> tuple[NamingExample, ...]:
        folder = self.folder_name(
            values, _SAMPLE_TITLE, _SAMPLE_YEAR, record_identifiers(_SAMPLES[0][1])
        )
        examples = [NamingExample("series_folder", folder)]
        for key, record, count, _field in _SAMPLES:
            examples.append(NamingExample(key, self._example(values, record, count)))
        return tuple(examples)

    def _example(self, values: Mapping[str, str], record: TvRecord, count: int) -> str:
        folder = self.folder_name(values, record.title, _SAMPLE_YEAR, record_identifiers(record))
        layout = render_episode_layout(values, record, record.episodes[:count], _SAMPLE_FILE)
        return str(PurePosixPath(folder, *layout.parts[1:-1], layout.parts[-1] + _SAMPLE_SUFFIX))

    def metadata_folder(self, values: Mapping[str, str], metadata: MetadataResult) -> str:
        return self.folder_name(
            values, metadata.title, metadata.year, metadata_identifiers(metadata)
        )

    def folder_name(
        self,
        values: Mapping[str, str],
        title: str,
        year: int | None,
        identifiers: Mapping[str, str],
    ) -> str:
        tokens = _series_values(title, identifiers) | _year_values(title, year)
        return render_segment(values[SERIES_FOLDER], tokens, cleaning_of(values))


NAMING = TvNaming()
