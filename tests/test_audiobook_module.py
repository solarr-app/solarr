"""Unit tests for AudiobookModule, AudiobookReleaseReader, and ABS naming."""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from pathlib import Path, PurePosixPath

import pytest

from solarr.acquisition.contract import HostMediaModule
from solarr.managed_paths import staged_name
from solarr.media import (
    AUDIO_SUFFIXES,
    AUDIOBOOK_NAMING,
    AudiobookEdition,
    AudiobookModule,
    AudiobookRecord,
    AudiobookReleaseReader,
    ClaimCoordinator,
    ContentClassifier,
    ImportLayout,
    ImportUnit,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
    TitleReading,
    UnitCompleteness,
    UnitPart,
)
from solarr.media._naming import resolve_values
from solarr.media.audiobook import AudiobookReading
from solarr.media.info import (
    AudioTrack,
    FfprobeReader,
    MediaFacts,
    VideoTrack,
)
from solarr.quality.definitions import AUDIOBOOK_DOMAIN, grade_audio_facts
from solarr.storage.schema import AudiobookTargetRow
from solarr_parser import Revision
from solarr_plugin_api import (
    MetadataCollection,
    MetadataCredit,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
)


def _book(
    key: str = "dune",
    title: str = "Dune",
    *,
    author: str = "Frank Herbert",
    narrator: str = "Scott Brick",
    series: str = "",
    series_position: str = "",
    year: int | None = 1965,
    asin: str | None = "B002V1OF70",
    isbn: str | None = None,
    release_date: date | None = date(1965, 8, 1),
    aliases: tuple[str, ...] = (),
    extra_editions: tuple[tuple[str, tuple[str, ...]], ...] = (),
) -> AudiobookRecord:
    target = LibraryTarget("audiobook", key)
    editions = (
        AudiobookEdition(MediaItem(target, "default"), is_default=True),
        *(
            AudiobookEdition(MediaItem(target, edition_key), edition_aliases)
            for edition_key, edition_aliases in extra_editions
        ),
    )
    return AudiobookRecord(
        target=target,
        title=title,
        aliases=aliases,
        year=year,
        editions=editions,
        author=author,
        narrator=narrator,
        series=series,
        series_position=series_position,
        asin=asin,
        isbn=isbn,
        release_date=release_date,
    )


def test_audiobook_naming_matches_audiobookshelf_layout() -> None:
    assert AUDIO_SUFFIXES == frozenset(
        {".m4b", ".m4a", ".mp3", ".flac", ".ogg", ".opus", ".aac", ".wma", ".wav", ".aiff", ".aif"}
    )
    # Only ``target_metadata`` stores it.
    assert "publisher" not in AudiobookTargetRow.__table__.columns

    values = resolve_values(AUDIOBOOK_NAMING.fields, None)
    assert values["author_folder"] == "{Author}"
    assert values["series_folder"] == "{Series}"
    assert values["book_folder"] == "{Book Title} {{{Narrator}}}{ [Asin]}"
    assert (
        values["series_book_folder"]
        == "{Series Position:00} - {Book Title} {{{Narrator}}}{ [Asin]}"
    )
    assert values["single_file"] == "{Book Title}"
    assert values["part_file"] == "{Part:00} - {Book Title}"
    assert AUDIOBOOK_NAMING.problems(values) == {}

    series_book = _book(
        series="Dune Chronicles",
        series_position="1",
        narrator="Scott Brick",
    )
    fractional = _book(
        key="dune-1-5",
        title="Dune Short",
        series="Dune Chronicles",
        series_position="1.5",
        narrator="Scott Brick",
    )
    standalone_narrated = _book(
        key="stand-1", title="The Dragon in the Sea", narrator="Scott Brick"
    )
    standalone_plain = _book(key="stand-2", title="The Dragon in the Sea", narrator="")

    module = AudiobookModule(
        "audiobook", (series_book, fractional, standalone_narrated, standalone_plain)
    )
    assert module.import_layout((series_book.editions[0].item,)) == PurePosixPath(
        "Frank Herbert/Dune Chronicles/01 - Dune {Scott Brick} [B002V1OF70]/Dune"
    )
    assert module.import_layout((fractional.editions[0].item,)) == PurePosixPath(
        "Frank Herbert/Dune Chronicles/01.5 - Dune Short {Scott Brick} [B002V1OF70]/Dune Short"
    )
    assert module.import_layout((standalone_narrated.editions[0].item,)) == PurePosixPath(
        "Frank Herbert/The Dragon in the Sea {Scott Brick} [B002V1OF70]/The Dragon in the Sea"
    )
    assert module.import_layout((standalone_plain.editions[0].item,)) == PurePosixPath(
        "Frank Herbert/The Dragon in the Sea [B002V1OF70]/The Dragon in the Sea"
    )

    multi_unit = ImportUnit(
        (
            UnitPart(Path("/dl/01.mp3"), "primary", position=1),
            UnitPart(Path("/dl/02.mp3"), "primary", position=2),
        )
    )
    assert module.unit_layout((series_book.editions[0].item,), multi_unit) == ImportLayout(
        PurePosixPath("Frank Herbert/Dune Chronicles/01 - Dune {Scott Brick} [B002V1OF70]"),
        (PurePosixPath("01 - Dune"), PurePosixPath("02 - Dune")),
    )
    assert module.unit_layout((series_book.editions[0].item,), ImportUnit(())) == ImportLayout(
        PurePosixPath("Frank Herbert/Dune Chronicles/01 - Dune {Scott Brick} [B002V1OF70]"),
        (),
    )

    meta = MetadataResult(
        kind=MetadataKind.AUDIOBOOK,
        title="Dune Messiah",
        identifiers=(MetadataIdentifier("asin", "B000000001"),),
        credits=(
            MetadataCredit("author", "Frank Herbert"),
            MetadataCredit("author", "Frank Herbert"),
            MetadataCredit("narrator", "Scott Brick"),
            MetadataCredit("narrator", "Scott Brick"),
        ),
        collection=MetadataCollection(
            "Dune Chronicles", MetadataIdentifier("series", "dune"), position="2"
        ),
    )
    assert (
        AUDIOBOOK_NAMING.metadata_folder(values, meta)
        == "Frank Herbert/Dune Chronicles/02 - Dune Messiah {Scott Brick} [B000000001]"
    )

    bad_part = resolve_values(AUDIOBOOK_NAMING.fields, {"part_file": "{Book Title}"})
    assert "Part" in AUDIOBOOK_NAMING.problems(bad_part)["part_file"]
    bad_disc_part = resolve_values(
        AUDIOBOOK_NAMING.fields, {"part_file": "{Disc:00} - {Part:00} - {Book Title}"}
    )
    assert "unsupported token {Disc:00}" in AUDIOBOOK_NAMING.problems(bad_disc_part)["part_file"]
    bad_disc_single = resolve_values(
        AUDIOBOOK_NAMING.fields, {"single_file": "{Disc:00} - {Book Title}"}
    )
    assert (
        "unsupported token {Disc:00}" in AUDIOBOOK_NAMING.problems(bad_disc_single)["single_file"]
    )

    target = LibraryTarget("audiobook", "invalid")
    with pytest.raises(ValueError, match="at least one item"):
        AudiobookRecord(target, "Empty", (), None, ())
    with pytest.raises(ValueError, match="exactly one default"):
        AudiobookRecord(target, "None", (), None, (AudiobookEdition(MediaItem(target, "a")),))
    with pytest.raises(ValueError, match="exactly one default"):
        AudiobookRecord(
            target,
            "Two",
            (),
            None,
            (
                AudiobookEdition(MediaItem(target, "a"), is_default=True),
                AudiobookEdition(MediaItem(target, "b"), is_default=True),
            ),
        )
    with pytest.raises(ValueError, match="duplicate"):
        AudiobookRecord(
            target,
            "Dup",
            (),
            None,
            (
                AudiobookEdition(MediaItem(target, "a"), is_default=True),
                AudiobookEdition(MediaItem(target, "a")),
            ),
        )


def test_audiobook_classifier_groups_and_orders_chapters_naturally_and_refines_with_tags(
    tmp_path: Path,
) -> None:
    module = AudiobookModule("audiobook", (_book(),))
    assert isinstance(module, ContentClassifier)
    assert module.content_suffixes == AUDIO_SUFFIXES

    book_dir = tmp_path / "Dune"
    disc1 = book_dir / "Disc 1"
    disc2 = book_dir / "Disc 2"
    files = [
        disc2 / "1.mp3",
        disc1 / "10.mp3",
        disc1 / "2.mp3",
        disc1 / "1.mp3",
        book_dir / "cover.jpg",
        book_dir / "metadata.json",
    ]
    for number in range(3, 10):
        files.append(disc1 / f"{number}.mp3")

    units = module.group_manual_files(tmp_path, files)
    assert len(units) == 1
    expected_paths = [*(disc1 / f"{n}.mp3" for n in range(1, 11)), disc2 / "1.mp3"]
    assert [part.source for part in units[0].parts] == expected_paths
    assert [part.position for part in units[0].parts] == list(range(1, 12))
    assert units[0].representative == disc1 / "1.mp3"

    facts = {
        disc1 / "1.mp3": MediaFacts(
            "mp3",
            60.0,
            None,
            (AudioTrack("mp3", bitrate=128_000),),
            tags=(("disc", "2/2"), ("track", "1/1")),
        ),
        disc2 / "1.mp3": MediaFacts(
            "mp3",
            60.0,
            None,
            (AudioTrack("mp3", bitrate=128_000),),
            tags=(("disc", "1/2"), ("track", "1/10")),
        ),
        disc1 / "2.mp3": MediaFacts(
            "mp3",
            60.0,
            None,
            (AudioTrack("mp3", bitrate=128_000),),
            tags=(("disc", "1/2"), ("track", "2/10")),
        ),
    }
    subset = ImportUnit(
        (
            UnitPart(disc1 / "1.mp3", "primary", position=1),
            UnitPart(disc1 / "2.mp3", "primary", position=2),
            UnitPart(disc2 / "1.mp3", "primary", position=3),
        ),
        representative=disc1 / "1.mp3",
    )
    ordered = module.order_unit_parts(subset, facts)
    assert [part.source for part in ordered.parts] == [
        disc2 / "1.mp3",
        disc1 / "2.mp3",
        disc1 / "1.mp3",
    ]
    assert [part.position for part in ordered.parts] == [1, 2, 3]
    assert ordered.representative == disc2 / "1.mp3"

    multi_m4b = [str(tmp_path / "Book One.m4b"), str(tmp_path / "Book Two.m4b")]
    classified = module.classify_transfer(multi_m4b, requested_items=1)
    assert len(classified) == 1
    assert classified[0].completeness is UnitCompleteness.AMBIGUOUS
    assert "m4b" in classified[0].reason.casefold()

    disc_m4b = module.group_manual_files(
        tmp_path,
        [book_dir / "Disc 1" / "Book.m4b", book_dir / "Disc 2" / "Book.m4b"],
    )
    assert [[part.source for part in unit.parts] for unit in disc_m4b] == [
        [book_dir / "Disc 1" / "Book.m4b"],
        [book_dir / "Disc 2" / "Book.m4b"],
    ]


def test_audiobook_classifier_valid_probe_rejects_audio_less_files() -> None:
    module = AudiobookModule("audiobook", (_book(),))
    assert module.valid_probe(None) is None
    assert module.valid_probe(MediaFacts("mp4", 30.0, VideoTrack("h264"), audio=())) is not None
    assert module.valid_probe(MediaFacts("mp3", 30.0, None, audio=())) is not None
    assert module.valid_probe(MediaFacts("mp3", 30.0, None, audio=(AudioTrack("mp3"),))) is None


def test_path_readings_are_unchanged() -> None:
    (reading,) = AudiobookReleaseReader().parse_path_candidates(
        "Frank Herbert/Dune (1965) [B002V1OF70]/Dune MP3-GRP.mp3"
    )
    assert (reading.quality_definition_id, reading.release_group, reading.languages) == (
        None,
        None,
        (),
    )
    assert isinstance(reading.detail, AudiobookReading)
    assert reading.detail.name is None
    assert (reading.detail.asin, reading.detail.year) == ("B002V1OF70", 1965)
    assert "dune" in reading.detail.candidates


def test_audiobook_module_presentations_monitoring_and_manual_matching(tmp_path: Path) -> None:
    dune = _book(
        extra_editions=(("graphic-audio", ("Graphic Audio",)),),
        release_date=date(2026, 6, 1),
    )
    movie_target = LibraryTarget("movie", "dune-movie")
    movie = MovieRecord(
        movie_target,
        "Dune",
        (),
        2021,
        (MovieEdition(MediaItem(movie_target, "default"), is_default=True),),
    )

    reader = AudiobookReleaseReader()
    assert reader.domain == AUDIOBOOK_DOMAIN
    assert reader.parse_title("Dune.2021.1080p.BluRay.x264-GROUP") is None
    assert reader.parse_candidates("Dune.2021.1080p.BluRay.x264-GROUP") == ()
    assert reader.parse_path_candidates("Dune.2021.1080p.BluRay.mkv") == ()

    module = AudiobookModule("audiobook", (dune,), reader=reader)
    movie_module = MovieModule("movie", (movie,))
    host_module: HostMediaModule = module
    assert host_module.owner == "audiobook"
    assert module.feed_categories == (3030,)
    assert module.expand(dune.target) == (dune.editions[0].item, dune.editions[1].item)

    (presentation,) = module.presentations()
    assert presentation.kind == "audiobook"
    assert presentation.title == "Dune"
    assert [item.label for item in presentation.items] == ["Dune", "Graphic Audio"]

    default_lost = module.lost_file_monitoring(dune.target, frozenset({"default"}))
    assert default_lost.target is False
    assert default_lost.items == {}
    edition_lost = module.lost_file_monitoring(dune.target, frozenset({"graphic-audio"}))
    assert edition_lost.target is None
    assert edition_lost.items == {"graphic-audio": False}

    meta = MetadataResult(
        kind=MetadataKind.AUDIOBOOK,
        title="Dune",
        identifiers=(MetadataIdentifier("asin", "B002V1OF70"),),
        publisher="Macmillan Audio",
    )
    facts_before = module.library_facts(dune.target, meta, frozenset(), date(2026, 5, 1))
    assert facts_before.origin == "Macmillan Audio"
    assert facts_before.upcoming == date(2026, 6, 1)
    assert facts_before.latest is None
    facts_after = module.library_facts(dune.target, meta, frozenset(), date(2026, 7, 1))
    assert facts_after.upcoming is None
    assert facts_after.latest == date(2026, 6, 1)

    coordinator = ClaimCoordinator((movie_module, module))
    audio_claims = coordinator.resolve_path("Frank Herbert/Dune {Scott Brick}/01 - Dune.mp3")
    assert {claim.target for claim in audio_claims} == {dune.target}
    video_claims = coordinator.resolve_path("Dune.2021.1080p.BluRay.mkv")
    assert {claim.target for claim in video_claims} == {movie_target}
    video_release_claims = coordinator.resolve("Dune.2021.1080p.BluRay.x264-GROUP")
    assert {claim.target for claim in video_release_claims} == {movie_target}
    edition_claims = coordinator.resolve_path("Dune [Graphic Audio]/Dune.m4b")
    selected = module.select(dune.target, edition_claims)
    assert selected[0].items == (dune.editions[1].item,)

    reading = module.unmatched_title_reading(
        tmp_path,
        ImportUnit(
            (UnitPart(tmp_path / "Foundation (1951)" / "Disc 1" / "01.mp3", "primary"),),
            representative=tmp_path / "Foundation (1951)" / "Disc 1" / "01.mp3",
        ),
    )
    assert reading == TitleReading("Foundation", 1951)

    parent_year = module.unmatched_title_reading(
        tmp_path,
        ImportUnit(
            (UnitPart(tmp_path / "Foundation (1951)" / "Foundation.m4b", "primary"),),
            representative=tmp_path / "Foundation (1951)" / "Foundation.m4b",
        ),
    )
    assert parent_year == TitleReading("Foundation", 1951)

    assert module.possible_targets("Dune.m4b", ()) == (dune.target,)

    m4b = tmp_path / "Dune.m4b"
    m4b_facts = MediaFacts("mp4", 3600.0, None, (AudioTrack("aac", bitrate=160_000),))
    quality_id, revision = module.grade_manual_unit(
        ImportUnit((UnitPart(m4b, "primary"),), representative=m4b),
        None,
        {m4b: m4b_facts},
    )
    assert quality_id == "m4b-high"
    assert revision == Revision()

    fallback_mp3 = tmp_path / "01.mp3"
    mp3_facts = MediaFacts("mp3", 60.0, None, (AudioTrack("aac", bitrate=128_000),))
    fallback_quality, _fallback_rev = module.grade_manual_unit(
        ImportUnit(
            (UnitPart(m4b, "primary", position=1), UnitPart(fallback_mp3, "primary", position=2)),
            representative=m4b,
        ),
        None,
        {fallback_mp3: mp3_facts},
    )
    assert fallback_quality == grade_audio_facts(mp3_facts, fallback_mp3)
    assert fallback_quality != grade_audio_facts(mp3_facts, m4b)


def _recording(
    *,
    title: str = "Dune",
    authors: tuple[str, ...] = ("Frank Herbert",),
    narrators: tuple[str, ...] = ("Scott Brick",),
    series: str = "",
) -> tuple[MetadataResult, AudiobookRecord]:
    """One recording as discovery knows it, and as adding it stores it."""

    metadata = MetadataResult(
        MetadataKind.AUDIOBOOK,
        title,
        (MetadataIdentifier("audible", "com:B002V1OF70"),),
        year=1965,
        credits=(
            *(MetadataCredit("author", name) for name in authors),
            *(MetadataCredit("narrator", name) for name in narrators),
        ),
        collection=(
            MetadataCollection(series, MetadataIdentifier("audible", "com:SERIES1"), "1")
            if series
            else None
        ),
    )
    target = LibraryTarget("audiobook", "dune")
    record = AudiobookRecord(
        target,
        title,
        (),
        1965,
        (AudiobookEdition(MediaItem(target, "default"), is_default=True, narrators=narrators),),
        author=", ".join(authors),
        authors=authors,
        narrator=", ".join(narrators),
        series=series,
        series_position="1" if series else "",
        asin="B002V1OF70",
    )
    return metadata, record


def _layout(values: dict[str, str], record: AudiobookRecord, parts: int) -> ImportLayout:
    module = AudiobookModule("audiobook", (record,), values)
    unit = ImportUnit(
        tuple(
            UnitPart(Path(f"{number}.m4b"), "primary", position=number)
            for number in range(1, parts + 1)
        )
    )
    return module.unit_layout((record.editions[0].item,), unit)


@pytest.mark.parametrize(
    "stored",
    [
        {},
        {"book_folder": "{Book Title} [{Asin}]"},
        {"book_folder": "{Book Title} ({Year}) {Isbn}"},
        {"series_book_folder": "{Series Position:00} - {Book Title} {Asin}"},
        {"author_folder": "{Author} {Asin}", "series_folder": "{Series} {asin}"},
    ],
)
@pytest.mark.parametrize("series", ["", "Dune Chronicles"])
def test_the_folder_saved_at_add_is_the_folder_an_import_names(
    stored: dict[str, str], series: str
) -> None:
    values = resolve_values(AUDIOBOOK_NAMING.fields, stored)
    metadata, record = _recording(series=series)

    added = AUDIOBOOK_NAMING.metadata_folder(values, metadata)

    assert added == _layout(values, record, 1).target_folder.as_posix()
    if any("{Asin}" in text for key, text in stored.items() if key == "author_folder"):
        assert added.startswith("Frank Herbert B002V1OF70/")


def _audiobookshelf_reads(folder: str) -> tuple[str, str | None, str | None]:
    """The title, narrators and ASIN Audiobookshelf 3.0.1 takes from a book's folder.

    The patterns of ``getASIN`` and ``getNarrator``, in the order it applies them
    (``server/utils/scandir.js``).
    """

    name = PurePosixPath(folder).name
    asin = re.search(r"(?: |^)\[([A-Z0-9]{10})](?= |$)", name)
    if asin is not None:
        name = name.replace(asin[0], "", 1).strip()
    narrated = re.search(r"^(.*) \{(.*)\}$", name)
    title, narrators = (name, None) if narrated is None else narrated.groups()
    return title, narrators, None if asin is None else asin[1]


@pytest.mark.parametrize("series", ["", "Dune Chronicles"])
@pytest.mark.parametrize("narrators", [(), ("Scott Brick",), ("Scott Brick", "Simon Vance")])
def test_audiobookshelf_reads_the_asin_from_a_default_folder(
    series: str, narrators: tuple[str, ...]
) -> None:
    values = resolve_values(AUDIOBOOK_NAMING.fields, None)
    metadata, _record = _recording(series=series, narrators=narrators)

    folder = AUDIOBOOK_NAMING.metadata_folder(values, metadata)

    assert _audiobookshelf_reads(folder) == (
        "01 - Dune" if series else "Dune",
        ", ".join(narrators) or None,
        "B002V1OF70",
    )


@pytest.mark.parametrize("series", ["", "Dune Chronicles"])
@pytest.mark.parametrize("narrator", ["", "Scott Brick"])
def test_a_book_without_an_asin_leaves_nothing_in_its_folder(series: str, narrator: str) -> None:
    book = _book(series=series, series_position="1", narrator=narrator, asin=None)
    values = resolve_values(AUDIOBOOK_NAMING.fields, None)

    folder = _layout(values, book, 1).target_folder

    title = "01 - Dune" if series else "Dune"
    assert folder.name == (f"{title} {{{narrator}}}" if narrator else title)


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        # The folder states the ASIN already: only another region's copy has it.
        ({}, ["Dune {Scott Brick} [B002V1OF70] [com-B002V1OF70]"]),
        (
            {"book_folder": "{Book Title}{ [Asin]} {{{Narrator}}}"},
            ["Dune [B002V1OF70] {Scott Brick} [com-B002V1OF70]"],
        ),
        (
            {"book_folder": "{Book Title}"},
            ["Dune [B002V1OF70]", "Dune [B002V1OF70] [com-B002V1OF70]"],
        ),
    ],
)
def test_audiobookshelf_reads_the_asin_from_a_folder_that_was_taken(
    stored: dict[str, str], expected: list[str]
) -> None:
    values = resolve_values(AUDIOBOOK_NAMING.fields, stored)
    metadata, _record = _recording()

    folders = AUDIOBOOK_NAMING.disambiguated_folders(values, metadata)

    assert [PurePosixPath(folder).name for folder in folders] == expected
    assert {_audiobookshelf_reads(folder)[2] for folder in folders} == {"B002V1OF70"}


def test_a_taken_folder_has_an_alternative_without_a_region() -> None:
    values = resolve_values(AUDIOBOOK_NAMING.fields, None)
    metadata, _record = _recording()
    metadata = replace(metadata, identifiers=(MetadataIdentifier("asin", "B002V1OF70"),))

    folders = AUDIOBOOK_NAMING.disambiguated_folders(values, metadata)

    assert folders
    assert AUDIOBOOK_NAMING.metadata_folder(values, metadata) not in folders


def test_a_region_in_a_folder_is_not_read_as_a_title() -> None:
    values = resolve_values(AUDIOBOOK_NAMING.fields, None)
    metadata, record = _recording()
    metadata = replace(metadata, identifiers=(MetadataIdentifier("audible", "it:0593102355"),))
    dune = replace(record, asin="0593102355")
    module = AudiobookModule("audiobook", (dune, _book(key="it", title="It", asin=None)))
    (folder,) = AUDIOBOOK_NAMING.disambiguated_folders(values, metadata)

    claims = ClaimCoordinator((module,)).resolve_path(f"{folder}/Dune.m4b")

    assert {claim.target for claim in claims} == {dune.target}


_FULL_CAST = tuple(f"Narrator Number {number:02}" for number in range(20))
_LONG_NAMES: dict[str, dict[str, object]] = {
    "full cast": {"narrators": _FULL_CAST, "series": "Dune Chronicles"},
    "many authors": {"authors": tuple(f"Author Number {number:02}" for number in range(30))},
    "multi-byte": {
        "title": "砂の惑星" * 40,
        "authors": ("フランク・ハーバート" * 20,),
        "narrators": tuple("スコット・ブリック" * 3 for _ in range(9)),
        "series": "デューン" * 60,
    },
    "one long name": {"narrators": ("x" * 400,), "title": "y" * 400},
}
_CROWDED = {
    "series_book_folder": "{Series} {Series Position} - {Book Title} {Author} {{{Narrator}}} {Asin}",
    "book_folder": "{Book Title} - {Author} {{{Narrator}}} ({Year}) [{Asin}]",
    "single_file": "{Book Title} - {Author} - {Narrator}",
    "part_file": "{Book Title} - {Narrator} - {Part:00}",
}


@pytest.mark.parametrize("stored", [{}, _CROWDED], ids=["default", "crowded"])
@pytest.mark.parametrize("case", list(_LONG_NAMES))
def test_long_names_still_make_folders_and_files(
    tmp_path: Path, case: str, stored: dict[str, str]
) -> None:
    values = resolve_values(AUDIOBOOK_NAMING.fields, stored)
    metadata, record = _recording(**_LONG_NAMES[case])  # ty: ignore[invalid-argument-type]
    single = _layout(values, record, 1)
    several = _layout(values, record, 2)

    assert AUDIOBOOK_NAMING.metadata_folder(values, metadata) == single.target_folder.as_posix()
    *_, longest = AUDIOBOOK_NAMING.disambiguated_folders(values, metadata)
    assert longest.endswith(" [B002V1OF70] [com-B002V1OF70]")
    (tmp_path / longest).mkdir(parents=True)
    folder = tmp_path / single.target_folder
    folder.mkdir(parents=True, exist_ok=True)
    names = [*single.relative_files, *several.relative_files]
    assert len(set(several.relative_files)) == 2
    for name in names:
        destination = folder / f"{name}.opus"
        staged_name(destination).write_bytes(b"")
        destination.write_bytes(b"")


def test_a_cast_too_long_for_a_name_keeps_whole_names() -> None:
    values = resolve_values(AUDIOBOOK_NAMING.fields, None)
    metadata, _record = _recording(narrators=_FULL_CAST)

    book = PurePosixPath(AUDIOBOOK_NAMING.metadata_folder(values, metadata)).name

    kept = book.removeprefix("Dune {").removesuffix("} [B002V1OF70]").split(", ")
    assert kept == list(_FULL_CAST[: len(kept)])
    assert 1 < len(kept) < len(_FULL_CAST)


def _tagged(*tags: tuple[str, str]) -> MediaFacts:
    return MediaFacts("mp3", 60.0, None, (AudioTrack("mp3", bitrate=128_000),), tags=tags)


def _order(names: list[str], tags: Mapping[str, tuple[tuple[str, str], ...]]) -> list[str]:
    module = AudiobookModule("audiobook", (_book(),))
    root = Path("/incoming")
    (unit,) = module.group_manual_files(root, [root / "Dune" / name for name in names])
    facts = {root / "Dune" / name: _tagged(*stated) for name, stated in tags.items()}
    ordered = module.order_unit_parts(unit, facts)
    assert [part.position for part in ordered.parts] == list(range(1, len(names) + 1))
    return [part.source.relative_to(root / "Dune").as_posix() for part in ordered.parts]


TWO_DISCS = ["CD 1/a.mp3", "CD 1/b.mp3", "Disk 02/c.mp3", "Disk 02/d.mp3"]
#: In each disc folder the names run against the tracks.
BACKWARDS = ["CD 1/b.mp3", "CD 1/a.mp3", "Disk 02/d.mp3", "Disk 02/c.mp3"]


@pytest.mark.parametrize(
    ("tracks", "expected"),
    [
        # Tracks start over on each disc, and no file names its disc.
        ({"a": "2", "b": "1", "c": "2", "d": "1"}, BACKWARDS),
        # Tracks run on across the discs.
        ({"a": "2", "b": "1", "c": "4", "d": "3"}, BACKWARDS),
    ],
)
def test_a_disc_folder_stands_in_for_a_missing_disc_tag(
    tracks: dict[str, str], expected: list[str]
) -> None:
    tags = {name: (("track", tracks[Path(name).stem]),) for name in TWO_DISCS}

    assert _order(TWO_DISCS, tags) == expected


def test_disc_folders_outrank_disc_tags_that_say_one_disc() -> None:
    tracks = {"a": "2", "b": "1", "c": "2", "d": "1"}
    tags = {name: (("disc", "1"), ("track", tracks[Path(name).stem])) for name in TWO_DISCS}

    assert _order(TWO_DISCS, tags) == BACKWARDS


@pytest.mark.parametrize(
    "tracks",
    [
        # Every track says 1.
        {"01.mp3": "1", "02.mp3": "1", "10.mp3": "1"},
        # Two say the same.
        {"01.mp3": "3", "02.mp3": "1", "10.mp3": "1"},
        # Only some are tagged.
        {"10.mp3": "1", "02.mp3": "2"},
    ],
)
def test_tags_that_cannot_order_every_file_leave_the_names_order(
    tracks: dict[str, str],
) -> None:
    tags = {name: (("track", track),) for name, track in tracks.items()}

    assert _order(["10.mp3", "02.mp3", "01.mp3"], tags) == ["01.mp3", "02.mp3", "10.mp3"]


def test_files_without_disc_folders_or_tags_are_never_interleaved() -> None:
    names = ["Part A/1.mp3", "Part A/2.mp3", "Part B/1.mp3", "Part B/2.mp3"]
    module = AudiobookModule("audiobook", (_book(),))
    files = [Path("/incoming/Dune") / name for name in names]
    unit = ImportUnit(tuple(UnitPart(f, "primary", n) for n, f in enumerate(files, 1)))
    facts = {f: _tagged(("track", f.stem)) for f in files}

    assert [part.source for part in module.order_unit_parts(unit, facts).parts] == files


def _groups(names: list[str]) -> list[tuple[list[str], UnitCompleteness]]:
    module = AudiobookModule("audiobook", (_book(),))
    root = Path("/incoming")
    return [
        ([part.source.relative_to(root).as_posix() for part in unit.parts], unit.completeness)
        for unit in module.group_manual_files(root, [root / name for name in names])
    ]


@pytest.mark.parametrize(
    "names",
    [
        ["01 - Dune.mp3", "02 - Dune.mp3"],
        ["01.mp3", "02.mp3"],
        ["0001 - Dune.mp3", "0002 - Dune.mp3"],
        ["Dune - Chapter 1.mp3", "Dune - Chapter 2.mp3"],
        ["Dune (1 of 2).mp3", "Dune (2 of 2).mp3"],
        ["CD1/01 - The Desert.mp3", "CD2/01 - The Spice.mp3"],
    ],
)
def test_a_set_of_chapters_in_the_scanned_folder_is_one_book(names: list[str]) -> None:
    assert _groups(names) == [(names, UnitCompleteness.COMPLETE)]


@pytest.mark.parametrize(
    "names",
    [
        ["Dune.mp3", "Emma.mp3"],
        ["Dune 2.mp3", "Dune.mp3"],
        ["1984.mp3", "2001.mp3"],
    ],
)
def test_different_books_lying_in_the_scanned_folder_stay_apart(names: list[str]) -> None:
    assert _groups(names) == [([name], UnitCompleteness.AMBIGUOUS) for name in names]


def test_a_chapter_set_beside_a_loose_book_is_told_apart_from_it() -> None:
    assert _groups(["01 - Dune.mp3", "02 - Dune.mp3", "Emma.mp3"]) == [
        (["01 - Dune.mp3", "02 - Dune.mp3"], UnitCompleteness.COMPLETE),
        (["Emma.mp3"], UnitCompleteness.AMBIGUOUS),
    ]


@pytest.mark.parametrize("folder", ["", "Frank Herbert/Dune/"])
@pytest.mark.parametrize(
    "names",
    [
        ["01 - Prologue.mp3", "02 - The Desert.mp3"],
        ["01 Prologue.mp3", "02 The Desert.mp3"],
        ["Chapter 1 - Prologue.mp3", "Chapter 2 - Dust.mp3"],
        ["Dune 01 - Prologue.mp3", "Dune 02 - Arrakis.mp3"],
        # Names alone cannot tell these from chapter titles.
        ["01 - Book One.mp3", "02 - Book Two.mp3"],
    ],
)
def test_numbered_chapter_titles_are_one_book(folder: str, names: list[str]) -> None:
    paths = [folder + name for name in names]

    assert _groups(paths) == [(paths, UnitCompleteness.COMPLETE)]


@pytest.mark.parametrize("folder", ["", "Frank Herbert/"])
@pytest.mark.parametrize(
    "names",
    [
        ["Dune.mp3", "Emma.mp3"],
        ["Catch 22.mp3", "Fahrenheit 451.mp3"],
        ["3 Men in a Boat.mp3", "12 Angry Men.mp3"],
    ],
)
def test_differently_named_files_of_any_folder_stay_apart(folder: str, names: list[str]) -> None:
    paths = [folder + name for name in names]

    assert _groups(paths) == [([path], UnitCompleteness.AMBIGUOUS) for path in paths]


def test_chapter_titles_beside_another_file_wait_for_a_person() -> None:
    names = ["01 - Prologue.mp3", "02 - The Desert.mp3", "Emma.mp3"]

    assert _groups(names) == [
        (names[:2], UnitCompleteness.AMBIGUOUS),
        (names[2:], UnitCompleteness.AMBIGUOUS),
    ]


@pytest.mark.parametrize("folder", ["Volume", "Vol."])
def test_volume_folders_are_volumes_and_not_discs(folder: str) -> None:
    names = [f"Dune/{folder} 1/01.mp3", f"Dune/{folder} 2/01.mp3"]

    assert _groups(names) == [([name], UnitCompleteness.AMBIGUOUS) for name in names]


@pytest.mark.parametrize("folder", ["CD", "Disc", "Disk", "Part"])
def test_disc_folders_stay_one_book(folder: str) -> None:
    names = [f"Dune/{folder} 1/01.mp3", f"Dune/{folder} 2/01.mp3"]

    assert _groups(names) == [(names, UnitCompleteness.COMPLETE)]


def test_tags_that_cannot_order_every_file_keep_the_order_given() -> None:
    module = AudiobookModule("audiobook", (_book(),))
    files = [Path("/incoming/Dune") / name for name in ("b.mp3", "a.mp3")]
    unit = ImportUnit(tuple(UnitPart(f, "primary", n) for n, f in enumerate(files, 1)))

    assert [part.source for part in module.order_unit_parts(unit, {}).parts] == files


def test_a_book_yields_to_videos_and_never_takes_theme_music() -> None:
    module = AudiobookModule("audiobook", (_book(),))

    assert ".mkv" in module.yields_to
    film = Path("/incoming/Film")
    assert module.ignored_beside(film / "Theme.mp3") == (film,)
    for name in ("Theme-Music", "Soundtrack", "soundtracks", "OST"):
        assert module.ignored_beside(film / name / "01.mp3") == (film,)
    assert module.ignored_beside(Path("/incoming/Dune/01 - Theme.mp3")) == ()


def test_a_single_loose_book_and_loose_m4b_books_are_complete() -> None:
    assert _groups(["Dune.mp3"]) == [(["Dune.mp3"], UnitCompleteness.COMPLETE)]
    assert _groups(["Dune.m4b", "Emma.m4b"]) == [
        (["Dune.m4b"], UnitCompleteness.COMPLETE),
        (["Emma.m4b"], UnitCompleteness.COMPLETE),
    ]


def test_numbered_m4b_files_of_one_name_may_be_parts_of_it() -> None:
    names = ["Dune - Part 1.m4b", "Dune - Part 2.m4b"]

    assert _groups(names) == [([name], UnitCompleteness.AMBIGUOUS) for name in names]


def test_a_book_names_the_folder_it_was_read_from() -> None:
    module = AudiobookModule("audiobook", (_book(),))
    root = Path("/incoming")
    (unit,) = module.group_manual_files(root, [root / "Dune" / "CD1" / "01.mp3"])

    assert unit.folder == root / "Dune"


def test_a_file_tagged_as_another_recording_is_refused() -> None:
    record = _book(asin="B002V1OF70")
    module = AudiobookModule("audiobook", (record,))
    items = (record.editions[0].item,)

    assert module.contradiction(items, _tagged(("asin", "b002v1of70"))) is None
    assert module.contradiction(items, _tagged()) is None
    assert module.contradiction(items, _tagged(("asin", "not an asin"))) is None
    said = module.contradiction(items, _tagged(("asin", "B000000001")))
    assert said is not None
    assert "B000000001" in said


def test_a_part_template_must_leave_room_for_the_part_number() -> None:
    values = resolve_values(AUDIOBOOK_NAMING.fields, None)
    crowded = values | {"part_file": "x" * 240 + " {Part}"}

    assert set(AUDIOBOOK_NAMING.problems(crowded)) == {"part_file"}
    assert AUDIOBOOK_NAMING.problems(values | {"part_file": "x" * 180 + " {Part}"}) == {}


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="no ffmpeg"
)
@pytest.mark.parametrize("name", ["chapter.flac", "chapter.ogg"])
def test_disc_and_track_comments_are_read_from_flac_and_ogg(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-loglevel", "error",
            "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t", "0.2",
            "-metadata", "disc=2", "-metadata", "track=7", str(path),
        ],
        check=True,
    )  # fmt: skip
    ffprobe = shutil.which("ffprobe")
    assert ffprobe is not None

    tags = dict(FfprobeReader(ffprobe).read(path).tags)

    assert (tags["disc"], tags["track"]) == ("2", "7")
