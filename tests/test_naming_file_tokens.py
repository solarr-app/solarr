"""File facts, episode titles and character replacement in names.

ADR-0050 Decision 9. Each case pins one upstream ``FileNameBuilder`` rule as
Solarr renders it: quality, release group and custom-format tokens from the
file being imported, episode titles and the series year from the record, and
upstream's *replace illegal characters* with its colon formats.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path, PurePosixPath

import pytest

import solarr.storage.database
from solarr.media import (
    EpisodeRecord,
    FileFacts,
    LibraryTarget,
    MediaItem,
    TvModule,
    TvRecord,
)
from solarr.media._naming import Cleaning, clean_value, render_template, text_value
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import CustomFormat, ReleaseTitleSpecification, SizeSpecification
from solarr.quality.definitions import DEFAULT_PROFILE, QualityRegistry
from solarr.storage.database import migrate
from solarr_parser import InterpretationShape, Revision

_SHOW = LibraryTarget("tv", "the-show")
_ITEMS = tuple(MediaItem(_SHOW, f"s01e{number:02d}") for number in (1, 2))
_FILE = FileFacts(
    "WEBDL-1080p",
    version=2,
    release_group="RlsGrp",
    custom_formats=("x264", "DV"),
)


def _show(
    settings: dict[str, str],
    titles: tuple[str, str] = ("The Pilot (1)", "The Pilot (2)"),
    shape: InterpretationShape | None = None,
) -> TvModule:
    record = TvRecord(
        _SHOW,
        "The Show: Revisited?",
        (),
        tuple(
            EpisodeRecord(
                item,
                1,
                number,
                absolute_numbers=(number + 12,),
                air_date=date(2020, 1, number),
                title=title,
            )
            for number, (item, title) in enumerate(zip(_ITEMS, titles, strict=True), start=1)
        ),
        preferred_shape=shape,
        year=2019,
    )
    return TvModule("tv", (record,), settings)


def _name(module: TvModule, count: int = 1, file: FileFacts | None = _FILE) -> str:
    return PurePosixPath(module.import_layout(_ITEMS[:count], file)).name


@pytest.mark.parametrize(
    ("cleaning", "expected"),
    [
        # Solarr's own cleaning: unsafe runs between words become a space.
        (Cleaning(), "Heist Part 2 AC DC Who Me"),
        # Upstream's replacement: the colon format, then its character table.
        (Cleaning(True, "delete"), "Heist Part 2! AC+DC Who! Me-"),
        (Cleaning(True, "dash"), "Heist- Part 2! AC+DC Who! Me-"),
        (Cleaning(True, "space_dash"), "Heist - Part 2! AC+DC Who! Me-"),
        (Cleaning(True, "space_dash_space"), "Heist - Part 2! AC+DC Who! Me-"),
        (Cleaning(True, "smart"), "Heist - Part 2! AC+DC Who! Me-"),
    ],
)
def test_a_value_is_cleaned_as_the_settings_say(cleaning: Cleaning, expected: str) -> None:
    assert clean_value('Heist: Part 2? AC/DC "Who?" Me*', cleaning) == expected


def test_smart_spells_a_colon_without_a_space_as_a_dash() -> None:
    assert clean_value("10:30 Show: Live", Cleaning(True, "smart")) == "10-30 Show - Live"


def test_a_bare_release_group_falls_back_to_the_application_name() -> None:
    values = {"Release Group": text_value(None)}

    assert render_template("{Release Group}", values) == "Solarr"
    assert render_template("x{-Release Group}", values) == "x"
    assert render_template("x{ [Release Group]}", values) == "x"


def test_an_episode_file_names_its_quality_group_formats_title_and_year() -> None:
    module = _show(
        {
            "standard_episode": "{Series TitleYear} - S{season:00}E{episode:00} - "
            "{Episode Title} [{Custom Formats }{Quality Full}]{-Release Group}",
        }
    )

    assert _name(module) == (
        "The Show Revisited (2019) - S01E01 - The Pilot (1) [x264 DV WEBDL-1080p Proper]-RlsGrp"
    )


def test_without_file_facts_the_file_tokens_render_empty() -> None:
    module = _show(
        {"standard_episode": "{Series Title} - S{season:00}E{episode:00}{-Release Group}"}
    )

    assert _name(module, file=None) == "The Show Revisited - S01E01"


def test_an_anime_revision_is_its_version() -> None:
    module = _show(
        {"anime_episode": "{Series Title} - {absolute:000} [{Quality Full}]"},
        shape=InterpretationShape.ABSOLUTE_EPISODE,
    )

    assert _name(module) == "The Show Revisited - 013 [WEBDL-1080p v2]"


def test_a_real_release_says_so() -> None:
    module = _show({"standard_episode": "S{season:00}E{episode:00} {Quality Full} {Series Title}"})
    real = FileFacts("Bluray-1080p", version=1, real=1)

    assert _name(module, file=real) == "S01E01 Bluray-1080p REAL The Show Revisited"


@pytest.mark.parametrize(
    ("titles", "plain", "clean"),
    [
        # Parts of one story share a title: upstream names it once.
        (("The Pilot (1)", "The Pilot (2)"), "The Pilot", "The Pilot"),
        (("Heist: Part 1", "Heist: Part 2"), "Heist", "Heist"),
        (("One?", "Two."), "One + Two", "One and Two"),
    ],
)
def test_several_episodes_join_their_titles(
    titles: tuple[str, str], plain: str, clean: str
) -> None:
    module = _show(
        {"standard_episode": "S{season:00}E{episode:00} {Episode Title} = {Episode CleanTitle}"},
        titles,
    )

    assert _name(module, count=2) == f"S01E01E02 {plain} = {clean}"


def test_long_episode_titles_are_shortened_to_fit_one_path_segment() -> None:
    long = "A Very Long Episode Title That Goes On " * 6
    module = _show(
        {"standard_episode": "{Series Title} - S{season:00}E{episode:00} - {Episode Title}"},
        (long + "Begins", long + "Ends"),
    )

    name = _name(module, count=2)

    assert len((name + ".m2ts").encode()) <= 255
    assert name.startswith("The Show Revisited - S01E01E02 - A Very Long Episode Title")
    # Both titles do not fit, nor do the first and last together: the first
    # one is cut and marked with upstream's ellipsis.
    assert name.endswith("...")


def test_the_policy_names_matched_formats_marked_for_renaming() -> None:
    def named(key: str, pattern: str, include: bool) -> CustomFormat:
        return CustomFormat(
            None, key, key.upper(), (ReleaseTitleSpecification(pattern),), True, include
        )

    policy = DecisionPolicy(
        QualityRegistry(),
        DEFAULT_PROFILE,
        (
            named("x264", r"\bx264\b", True),
            named("bluray", r"\bBluRay\b", False),
            named("hevc", r"\bx265\b", True),
        ),
    )

    facts = policy.naming_facts(
        "bluray-1080p", Revision(version=2), "Blade.Runner.1982.PROPER.1080p.BluRay.x264-GRP"
    )

    assert facts == FileFacts(
        "Bluray-1080p",
        version=2,
        real=0,
        release_title="Blade.Runner.1982.PROPER.1080p.BluRay.x264-GRP",
        release_group="GRP",
        custom_formats=("X264",),
    )
    assert policy.naming_facts("no-such-quality", Revision(), "x") is None


def test_the_migration_backfills_year_and_titles_from_stored_metadata(tmp_path: Path) -> None:
    """Existing series name their files fully before their next refresh."""

    from alembic import command
    from alembic.config import Config

    database = tmp_path / "library.db"
    config = Config()
    config.set_main_option(
        "script_location", str(Path(solarr.storage.database.__file__).with_name("migrations"))
    )
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{database.resolve()}")
    command.upgrade(config, "0043_indexer_categories")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO library_targets (id, owner, target_key) VALUES (1, 'tv', 'show')"
        )
        connection.execute("INSERT INTO tv_targets (target_id, title) VALUES (1, 'Show')")
        connection.execute(
            "INSERT INTO media_items (id, target_id, item_key, position) "
            "VALUES (1, 1, 'a', 0), (2, 1, 'b', 1)"
        )
        connection.execute(
            "INSERT INTO tv_episodes (item_id, season, number, daily_part) "
            "VALUES (1, 1, 1, 0), (2, 1, 2, 0)"
        )
        connection.execute(
            "INSERT INTO target_metadata (owner, target_key, provider_instance_key, refreshed, "
            "result_json) VALUES ('tv', 'show', 'provider', '2026-10-19 00:00:00', ?)",
            (
                (
                    '{"year": 2019, "episodes": ['
                    '{"season": 1, "number": 1, "title": "Pilot"},'
                    '{"season": 2, "number": 9, "title": "Elsewhere"}]}'
                ),
            ),
        )

    migrate(database)

    with sqlite3.connect(database) as connection:
        year = connection.execute("SELECT year FROM tv_targets").fetchone()
        titles = connection.execute(
            "SELECT item_id, title FROM tv_episodes ORDER BY item_id"
        ).fetchall()
        triggers = connection.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'trigger' "
            "AND tbl_name IN ('tv_targets', 'tv_episodes') "
            "AND name LIKE 'catalog_generation_%'"
        ).fetchone()
    assert year == (2019,)
    # An episode the document does not list keeps no title, never a guess.
    assert titles == [(1, "Pilot"), (2, None)]
    # Added in place, so the catalog-generation triggers (0038) survive.
    assert triggers == (6,)


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        # Upstream's default with no title or quality known ends at the number.
        ("{Series Title} - S{season:00}E{episode:00} - {Episode Title} {Quality Full}", "S01E01"),
        # Separators an empty token strands collapse to one.
        ("{Series.Title}.S{season:00}E{episode:00}.{Episode.Title}.{Quality.Full}.x", "S01E01.x"),
    ],
)
def test_separators_an_empty_token_strands_are_tidied(template: str, expected: str) -> None:
    module = _show({"standard_episode": template}, ("", ""))

    assert _name(module, file=None).endswith(expected)
    assert not _name(module, file=None).endswith((" ", "-", "."))


def test_a_name_that_lost_no_token_keeps_its_own_punctuation() -> None:
    module = _show(
        {"standard_episode": "S{season:00}E{episode:00} - {Episode Title}"}, ("Who?..", "")
    )

    # Upstream trims ``.?`` from a title; the dots between words are its own.
    assert _name(module, file=None) == "S01E01 - Who"
    titled = _show(
        {"standard_episode": "{Episode Title} -- S{season:00}E{episode:00}"}, ("A..B", "")
    )
    assert _name(titled, file=None) == "A..B -- S01E01"


def test_a_size_format_names_the_file_by_its_own_size() -> None:
    """One video of a pack is named on its own size, as it is recorded."""

    small = CustomFormat(None, "small", "Small", (SizeSpecification(0, 10 * 1024**3),), True, True)
    policy = DecisionPolicy(QualityRegistry(), DEFAULT_PROFILE, (small,))
    title = "Show.S01.1080p.WEB-DL.x264-GRP"

    episode = policy.naming_facts("webdl-1080p", Revision(), title, 4 * 1024**3)
    pack = policy.naming_facts("webdl-1080p", Revision(), title, 40 * 1024**3)

    assert episode is not None and episode.custom_formats == ("Small",)
    assert pack is not None and pack.custom_formats == ()


def test_a_replaced_colon_cannot_push_a_shortened_name_past_the_limit() -> None:
    colons = "a:" * 120
    module = _show(
        {
            "standard_episode": "S{season:00}E{episode:00} {Episode Title}",
            "replace_illegal_characters": "yes",
            "colon_replacement": "space_dash_space",
        },
        (colons, ""),
    )

    assert len((_name(module, file=None) + ".m2ts").encode()) <= 255
