"""What an audiobook release name states, and which of its words that explains."""

from __future__ import annotations

from typing import Any

import pytest

from solarr.media._audiobook_names import ReleaseName, read_release_name
from solarr.media.audiobook import AudiobookReading, AudiobookReleaseReader
from solarr_parser import Language


def _read(name: str) -> ReleaseName:
    reading = read_release_name(name)
    assert reading is not None
    return reading


def _unexplained(name: str) -> str:
    return " ".join(word.text for word in _read(name).words if not word.explained)


@pytest.mark.parametrize(
    ("name", "quality", "facts"),
    [
        (
            "Dune by Frank Herbert [ENG / M4B] [VIP]",
            "m4b-standard",
            {"languages": (Language.ENGLISH,)},
        ),
        (
            "Frank Herbert - Dune (Unabridged) [MP3] [64 Kbps]",
            "mp3-low",
            {"abridged": False},
        ),
        ("Dune by Frank Herbert [M4B] [128 Kbps]", "m4b-high", {}),
        (
            "Frank.Herbert.Dune.2007.MP3.192kbps.READ.BY.Scott.Brick-GRP",
            "mp3-high",
            {"year": 2007, "narrators": ("Scott Brick",), "group": "GRP"},
        ),
        ("Frank Herbert - Dune FLAC PROPER", "flac", {}),
        ("Dune by Frank Herbert", "unknown", {}),
        ("Dune by Frank Herbert [GER / MP3]", "mp3-standard", {"languages": (Language.GERMAN,)}),
        ("Dune (Abridged) by Frank Herbert [M4A]", "aac-standard", {"abridged": True}),
    ],
)
def test_reads_what_tracker_names_state(name: str, quality: str, facts: dict[str, Any]) -> None:
    reading = _read(name)
    assert reading.quality == quality
    assert {field: getattr(reading, field) for field in facts} == facts


def test_a_proper_is_a_later_revision() -> None:
    assert _read("Frank Herbert - Dune FLAC PROPER").revision.version == 2
    assert _read("The Proper Study by Ann Author [M4B]").revision.version == 1


@pytest.mark.parametrize(
    "name",
    [
        "Dune.2021.1080p.BluRay.x264-GRP",
        "Dune Part Two 2024 2160p WEB-DL",
        "Dune.S01E01.720p",
        "Dune.2021.mkv",
    ],
)
def test_uncategorised_film_names_are_never_read_as_audiobooks(name: str) -> None:
    assert read_release_name(name) is None


@pytest.mark.parametrize(
    "name",
    [
        "City of Bones by Cassandra Clare [ENG / epub]",
        "The Great Gatsby by F. Scott Fitzgerald [azw3]",
        "Dune by Frank Herbert [mobi]",
        "Dune by Frank Herbert.pdf",
        "Saga Volume 1 (cbz)",
        "Saga Volume 2 [cbr]",
        "Dune by Frank Herbert [kfx]",
        "Dune by Frank Herbert fb2",
        "Dune by Frank Herbert [djvu]",
        "Dune by Frank Herbert [lit]",
    ],
)
def test_ebook_only_names_have_no_reading(name: str) -> None:
    assert read_release_name(name) is None


@pytest.mark.parametrize(
    "name",
    ["City of Bones by Cassandra Clare [ENG / epub m4b]", "Dune by Frank Herbert [MP3 / CBR]"],
)
def test_an_audio_format_beside_an_ebook_word_is_read(name: str) -> None:
    assert read_release_name(name) is not None


def test_words_keep_what_no_rule_explains() -> None:
    assert _unexplained("Dune Messiah by Frank Herbert [ENG / M4B]") == "dune messiah frank herbert"
    left = _unexplained("Dune 1-6 by Frank Herbert [MP3]").split()
    assert {"1", "6"} <= set(left)


@pytest.mark.parametrize(
    ("name", "left"),
    [
        ("Frank Herbert - Dune (Unabridged) [M4B] [128 kbps] [21h 4m]", "frank herbert dune"),
        (
            "Dune by Frank Herbert [ENG / M4B / Audible / 44kHz / Stereo / VBR]",
            "dune frank herbert",
        ),
        ("The Stand Complete and Unabridged by Stephen King [M4B]", "the stand stephen king"),
        ("Dune by Frank Herbert [M4B] [21:04:00] [1.2 GB] [B002V1OF70]", "dune frank herbert"),
    ],
)
def test_technical_words_are_explained(name: str, left: str) -> None:
    assert _unexplained(name) == left


@pytest.mark.parametrize(
    ("name", "left"),
    [
        ("Dune Complete Saga [M4B]", "dune complete saga"),
        ("Dune Complete Books 1-6 [M4B]", "dune complete books 1 6"),
        ("Dune Complete [M4B]", "dune complete"),
        ("Dune (Complete) [Unabridged]", "dune complete"),
        ("Dune Complete - Unabridged", "dune complete"),
    ],
)
def test_complete_explains_nothing_beside_itself(name: str, left: str) -> None:
    assert _unexplained(name) == left


@pytest.mark.parametrize(
    "stated",
    [
        "Complete and Unabridged",
        "Complete & Unabridged",
        "Unabridged and Complete",
        "Complete Unabridged",
        "Complete.Un-Abridged",
        "Complete and Abridged",
    ],
)
def test_complete_beside_an_abridgement_word_is_explained(stated: str) -> None:
    assert "complete" not in _unexplained(f"Dune {stated} [M4B]").split()


@pytest.mark.parametrize("name", ["J.R.R. Tolkien", "J R R Tolkien", "JRR Tolkien"])
def test_initials_are_one_word(name: str) -> None:
    assert _unexplained(f"{name} - The Hobbit [M4B]") == "jrr tolkien hobbit"


@pytest.mark.parametrize(
    "name",
    [
        "The German Girl by Armando Lucas Correa [M4B]",
        "The English Patient [MP3]",
        "Stephen King - It [M4B]",
        "Dan Brown - Inferno [M4B]",
    ],
)
def test_a_title_word_is_not_a_language(name: str) -> None:
    reading = _read(name)
    assert reading.languages == ()
    left = _unexplained(name).split()
    assert {"german", "english", "it", "dan"} & {word.text for word in reading.words} <= set(left)


@pytest.mark.parametrize(
    "name", ["Dune.GERMAN.MP3-GRP", "Dune German 2007 MP3", "Dune (German) by Frank Herbert"]
)
def test_a_language_beside_technical_words_is_read(name: str) -> None:
    assert _read(name).languages == (Language.GERMAN,)


@pytest.mark.parametrize("name", ["1984 by George Orwell [M4B]", "2001 A Space Odyssey [M4B]"])
def test_a_leading_number_is_no_year(name: str) -> None:
    reading = _read(name)
    assert reading.year is None
    assert not reading.words[0].explained


def test_a_group_follows_a_technical_word() -> None:
    assert _read("Frank Herbert - Dune M4B-GRP").group == "GRP"
    reading = _read("Frank Herbert - Dune-Messiah")
    assert reading.group is None
    assert "messiah" in _unexplained("Frank Herbert - Dune-Messiah")


@pytest.mark.parametrize(
    ("name", "narrators"),
    [
        ("Dune [Narrated by Scott Brick & Simon Vance] [M4B]", ("Scott Brick", "Simon Vance")),
        ("Dune read by R.C. Bray MP3", ("R.C. Bray",)),
        ("Dune, narrated by Jean-Claude, Messiah", ("Jean-Claude",)),
        ("Dune read by Scott Brick - Messiah", ("Scott Brick",)),
        ("Dune read by one two three four five", ()),
    ],
)
def test_a_stated_narrator_ends_where_the_name_does(name: str, narrators: tuple[str, ...]) -> None:
    assert _read(name).narrators == narrators


ENG, GER = (Language.ENGLISH,), (Language.GERMAN,)


@pytest.mark.parametrize(
    ("name", "narrators", "left", "languages", "group"),
    [
        ("Dune read by Scott Brick ENG MP3", ("Scott Brick",), "dune", ENG, None),
        ("Dune.READ.BY.Scott.Brick.ENG.MP3-GRP", ("Scott Brick",), "dune", ENG, "GRP"),
        ("Dune.READ.BY.Scott.Brick.GERMAN.MP3", ("Scott Brick",), "dune", GER, None),
        (
            "Dune narrated by Scott Brick Complete [M4B]",
            ("Scott Brick",),
            "dune complete",
            (),
            None,
        ),
        ("Dune read by Scott Brick WEB MP3", ("Scott Brick",), "dune", (), None),
        ("Dune read by Scott Brick CD [M4B]", ("Scott Brick",), "dune cd", (), None),
        ("Dune narrated by Scott Brick The Messiah", ("Scott Brick",), "dune messiah", (), None),
        ("Dune read by the author [M4B]", (), "dune author", (), None),
        ("Dune read by Dawn French [M4B]", ("Dawn French",), "dune", (), None),
        ("Dune read by Cher by Weir", ("Cher",), "dune weir", (), None),
        ("Dune read by Scott Brick & ENG MP3", ("Scott Brick",), "dune", ENG, None),
        ("Dune.Read.By.Scott.Brick-Tribe", ("Scott Brick",), "dune", (), "Tribe"),
        ("Dune_read_by_Scott_Brick-Tribe", ("Scott Brick",), "dune", (), "Tribe"),
        ("Dune read by Scott Brick-Tribe", (), "dune scott brick tribe", (), None),
        ("Dune read by Mary Robinette-Kowal", (), "dune mary robinette kowal", (), None),
        ("Dune read by Scott Brick-GRP", ("Scott Brick",), "dune", (), "GRP"),
        ("Dune read by Scott Brick-grp", ("Scott Brick",), "dune", (), "grp"),
    ],
)
def test_a_narrator_takes_no_other_words(
    name: str,
    narrators: tuple[str, ...],
    left: str,
    languages: tuple[Language, ...],
    group: str | None,
) -> None:
    reading = _read(name)
    assert (reading.narrators, _unexplained(name)) == (narrators, left)
    assert (reading.languages, reading.group) == (languages, group)


@pytest.mark.parametrize("name", ["Dune WEB [M4B]", "The Web [M4B]"])
def test_a_source_word_is_explained_only_beside_a_technical_word(name: str) -> None:
    assert "web" in _unexplained(name).split()


@pytest.mark.parametrize(
    "name",
    [
        "Dune MP3 CD 1",
        "Dune MP3 DVD 2",
        "Dune MP3 CD.1",
        "Dune MP3 CD-1",
        "Dune MP3 CD1",
        "Dune MP3 CD 1 of 2",
    ],
)
def test_a_numbered_disc_is_no_source(name: str) -> None:
    assert any(word.startswith(("cd", "dvd")) for word in _unexplained(name).split())


@pytest.mark.parametrize("name", ["Dune MP3 CD", "Dune [MP3 CD]", "Dune 1 MP3 CD"])
def test_a_disc_without_a_number_is_a_source(name: str) -> None:
    assert not {"cd", "dvd"} & set(_unexplained(name).split())


def test_identifiers_are_read() -> None:
    reading = _read("Dune [B002V1OF70] [ISBN 9780441013593] [M4B]")
    assert (reading.asin, reading.isbn) == ("B002V1OF70", "9780441013593")
    assert _unexplained("Dune [B002V1OF70] [ISBN 9780441013593] [M4B]") == "dune"


def test_the_reader_carries_the_name_reading() -> None:
    reader = AudiobookReleaseReader()
    title = "Frank.Herbert.Dune.MP3.192kbps-GRP"
    reading = reader.parse_title(title)
    assert reading is not None
    assert (reading.quality_definition_id, reading.release_group) == ("mp3-high", "GRP")
    assert isinstance(reading.detail, AudiobookReading)
    assert reading.detail.name == read_release_name(title)
    assert reader.parse_candidates(title) == (reading,)
    assert reader.parse_with_context(title, "Dune") == (reading,)
    assert reader.release_group(title) == "GRP"
    assert reader.fallback_candidates(title) == ()


@pytest.mark.parametrize(
    ("code", "language"),
    [
        ("DEU", Language.GERMAN),
        ("GER", Language.GERMAN),
        ("ROM", Language.ROMANIAN),
        ("RUM", Language.ROMANIAN),
        ("RON", Language.ROMANIAN),
        ("CZE", Language.CZECH),
        ("CES", Language.CZECH),
        ("GRE", Language.GREEK),
        ("ELL", Language.GREEK),
        ("ICE", Language.ICELANDIC),
        ("ISL", Language.ICELANDIC),
        ("SLO", Language.SLOVAK),
        ("SLK", Language.SLOVAK),
        ("PER", Language.PERSIAN),
        ("FAS", Language.PERSIAN),
        ("ALB", Language.ALBANIAN),
        ("SQI", Language.ALBANIAN),
        ("GEO", Language.GEORGIAN),
        ("KAT", Language.GEORGIAN),
        ("FRE", Language.FRENCH),
        ("FRA", Language.FRENCH),
        ("DUT", Language.DUTCH),
        ("NLD", Language.DUTCH),
        ("CHI", Language.CHINESE),
        ("ZHO", Language.CHINESE),
    ],
)
def test_both_codes_of_a_language_are_read(code: str, language: Language) -> None:
    name = f"Dune by Frank Herbert [{code} / M4B]"
    assert _read(name).languages == (language,)
    assert _unexplained(name) == "dune frank herbert"


def test_a_code_ends_a_narrator() -> None:
    reading = _read("Dune.READ.BY.Scott.Brick.DEU.MP3-GRP")
    assert (reading.narrators, reading.languages) == (("Scott Brick",), (Language.GERMAN,))


@pytest.mark.parametrize(
    "name", ["Dune (MP3 CD-ROM)", "Dune MP3 CD ROM", "Dune [DVD-ROM]", "Rom by Ann Author [M4B]"]
)
def test_rom_is_not_always_romanian(name: str) -> None:
    assert _read(name).languages == ()
    assert "rom" in _unexplained(name).split()


@pytest.mark.parametrize(
    ("name", "narrators", "left"),
    [
        ("Dune (Performed by Scott Brick) MP3", ("Scott Brick",), "dune"),
        ("Dune.PERFORMED.BY.Scott.Brick.MP3-GRP", ("Scott Brick",), "dune"),
        ("Dune (Narrator: Scott Brick) [M4B]", ("Scott Brick",), "dune"),
        ("Dune - Narrator: Scott Brick [M4B]", ("Scott Brick",), "dune"),
        ("Dune [Narr. Scott Brick] [M4B]", ("Scott Brick",), "dune"),
        ("Dune, Narr.: S. Brick & Simon Vance [M4B]", ("S Brick", "Simon Vance"), "dune"),
        ("Dune (Gelesen von Simon Jäger) MP3", ("Simon Jäger",), "dune"),
        ("Dune gelesen von Max von Sydow und Cher MP3", ("Max von Sydow", "Cher"), "dune"),
        ("Dune (Lu par Jean Dupont et Anne Roy) MP3", ("Jean Dupont", "Anne Roy"), "dune"),
        ("Dune [Leído por Juan Paz y Eva Sol] MP3", ("Juan Paz", "Eva Sol"), "dune"),
        ("Dune [Leido por Juan Paz] MP3", ("Juan Paz",), "dune"),
        ("Dune read by Scott Brick performed by Cher", ("Scott Brick", "Cher"), "dune"),
        # No name follows the joining word.
        ("Dune gelesen von Cher und die Band [M4B]", ("Cher",), "dune und die band"),
        ("Dune (Gelesen von der Autorin) MP3", (), "dune der autorin"),
        ("Dune (Lu par l'auteur) MP3", (), "dune lauteur"),
        ("Dune (Gelesen von den Autoren) MP3", (), "dune den autoren"),
        ("Dune (Lu par les auteurs) MP3", (), "dune les auteurs"),
        ("Dune (Lu par son auteur) MP3", (), "dune son auteur"),
        ("Dune (Leído por los autores) MP3", (), "dune los autores"),
        ("Dune (Gelesen von Jan van der Berg) MP3", ("Jan van der Berg",), "dune"),
        ("Dune (Lu par Cher et) MP3", ("Cher",), "dune et"),
    ],
)
def test_other_credits_state_a_narrator(name: str, narrators: tuple[str, ...], left: str) -> None:
    assert (_read(name).narrators, _unexplained(name)) == (narrators, left)


@pytest.mark.parametrize(
    ("name", "left"),
    [
        ("The Narrator by Ann Author [M4B]", "the narrator ann author"),
        ("Ann Author - The Narrator: Dark Secrets [M4B]", "ann author narrator dark secrets"),
        ("Ann Author - Narrator [M4B]", "ann author narrator"),
        ("The Narrator - Ann Author [M4B]", "the narrator ann author"),
        ("Der.Narr.Ann.Author.MP3", "der narr ann author"),
        ("Ann Author - Der Narr. Roman [M4B]", "ann author der narr roman"),
        ("Lu Xun - Performed Lives [M4B]", "lu xun performed lives"),
    ],
)
def test_a_credit_word_in_a_title_names_nobody(name: str, left: str) -> None:
    assert (_read(name).narrators, _unexplained(name)) == ((), left)


@pytest.mark.parametrize(
    ("word", "abridged"),
    [
        ("Ungekürzt", False),
        ("UNGEKÜRZT", False),
        ("ungekuerzt", False),
        ("Un-gekürzt", False),
        ("Gekürzt", True),
        ("gekuerzt", True),
        ("Hörbuch", None),
        ("Hoerbuch", None),
        # The umlaut as a letter and a combining mark.
        ("Ungeku\u0308rzt", False),
    ],
)
def test_german_edition_words_are_read(word: str, abridged: bool | None) -> None:
    for name in (f"Dune ({word}) MP3", f"Dune.{word}.MP3-GRP"):
        assert _read(name).abridged is abridged
        assert _unexplained(name) == "dune"


@pytest.mark.parametrize(
    ("stated", "minutes"),
    [
        ("[3h 2m]", 182),
        ("[21h]", 1260),
        ("[M4B 21h]", 1260),
        ("[21 hrs / ENG]", 1260),
        ("[21 hrs and 4 mins]", 1264),
        ("[21 hours, 4 minutes]", 1264),
        ("[45 min]", 45),
        ("[21:04:30]", 1264),
        ("- 21h.4m", 1264),
        ("21h04m", 1264),
        ("[21h 4m] [21h 4m]", 1264),
    ],
)
def test_a_running_time_is_read(stated: str, minutes: int) -> None:
    runtime = _read(f"Dune by Frank Herbert {stated} [M4B]").runtime
    assert runtime is not None
    assert runtime.minutes == minutes


@pytest.mark.parametrize(
    "name",
    [
        "Dune by Frank Herbert [M4B]",
        "24 Hours by Greg Iles [M4B]",
        "Greg Iles - 24 Hours MP3",
        "Ann Author - Rome (24 Hours in Rome) [M4B]",
        "Ann Author - Racing (The 24 Hours of Le Mans) [M4B]",
        "Ann Author - Tales (5 Minute Stories) [M4B]",
        # Only the end of a number, or two answers.
        "Dune by Frank Herbert [10.5 hours] [M4B]",
        "Dune by Frank Herbert [10-12 hours] [M4B]",
        "Dune by Frank Herbert [3h 2m] [21h 4m] [M4B]",
        "Dune by Frank Herbert [0h 0m] [M4B]",
        "Dune by Frank Herbert [21:99:00] [M4B]",
        "Dune by Frank Herbert (10 - 12 hours) [M4B]",
        "Dune by Frank Herbert [21 Std - 4 Min] [M4B]",
        # An offer, a size, a sample and a time of day.
        "Dune by Frank Herbert [48h Freeleech] [M4B]",
        "Dune by Frank Herbert [Freeleech: 24 hours] [M4B]",
        "Dune by Frank Herbert [M4B 57M]",
        "Dune by Frank Herbert [Sample: 5 min] [M4B]",
        "Dune by Frank Herbert 2024-05-01 12:30:45 [M4B]",
    ],
)
def test_other_numbers_are_no_running_time(name: str) -> None:
    assert _read(name).runtime is None
