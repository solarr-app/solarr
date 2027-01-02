"""Real (non-corpus) tests for the public API surface itself."""

from __future__ import annotations

import dataclasses

import pytest

import solarr_parser as sp
from solarr_parser import (
    Episodes,
    InterpretationShape,
    Language,
    Modifier,
    ParsedRelease,
    Quality,
    Resolution,
    Revision,
    Source,
    TitleContext,
)

# A name two library targets can both claim: the episode reading titled
# "Series 2009" with S04E16, and the movie reading titled "Series" from 2009.
_OVERLAPPING = "Series.2009.416.HDTV-LOL"
# The numeric-shaped title neutral grammar eats as an NxMM marker (ADR-0011).
_NUMERIC_TITLE = "[Group] 3x3 Eyes - 01 [720p].mkv"
# States season/episode and absolute numbering at once.
_DOUBLE_NUMBERED = "Series Title (2010) - S01E01-02 (001-002) - Episode Title HDTV-720p"
_DAILY = "Series.Title.2015.09.07.Special.Guest.HDTV.x264-GROUP"


def _states_shape(release: ParsedRelease, shape: InterpretationShape) -> bool:
    """ADR-0011 Decision 2's four predicates, restated from the ADR rather than
    imported, so the contract tests do not check the parser against itself."""
    episodes = release.episodes
    if shape is InterpretationShape.UNNUMBERED:
        return episodes is None
    if episodes is None:
        return False
    if shape is InterpretationShape.SEASON_EPISODE:
        return bool(episodes.seasons or episodes.numbers or episodes.is_full_season)
    if shape is InterpretationShape.ABSOLUTE_EPISODE:
        return bool(episodes.absolute_numbers or episodes.special_absolute_numbers)
    return episodes.air_date is not None


def _claimed_by(release: ParsedRelease, context: TitleContext) -> bool:
    """Whether the context's title group names this interpretation's title."""
    target = {
        key for name in (context.title, *context.aliases) if (key := sp.normalize_title(name))
    }
    parsed = {
        key for name in (release.title, *release.all_titles) if (key := sp.normalize_title(name))
    }
    return bool(target & parsed)


def test_all_names_resolve() -> None:
    for name in sp.__all__:
        assert getattr(sp, name) is not None


def test_quality_defaults() -> None:
    quality = Quality()
    assert quality.source is Source.UNKNOWN
    assert quality.resolution is Resolution.UNKNOWN
    assert quality.modifier is Modifier.NONE
    assert quality.revision == Revision(version=1, real=0, is_repack=False)


def test_resolution_is_ordered() -> None:
    assert Resolution.R480 < Resolution.R720 < Resolution.R1080 < Resolution.R2160
    assert Resolution.UNKNOWN < Resolution.R360


def test_parsed_release_is_frozen() -> None:
    release = ParsedRelease(
        release_title="raw",
        title="Show",
        title_without_year="Show",
        normalized_title="show",
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        release.title = "Other"  # ty: ignore[invalid-assignment] -- the test asserts the runtime refusal


def test_parsed_release_defaults() -> None:
    release = ParsedRelease(
        release_title="raw",
        title="Show",
        title_without_year="Show",
        normalized_title="show",
    )
    assert release.year is None
    assert release.quality == Quality()
    # the constructor default matches the parser's "nothing detected" output
    assert release.languages == (Language.UNKNOWN,)
    assert release.episodes is None
    assert release.edition is None
    assert release.all_titles == ()


def test_episodes_facet_is_frozen_and_hashable() -> None:
    episodes = Episodes(seasons=(1,), numbers=(2, 3))
    assert hash(episodes) == hash(Episodes(seasons=(1,), numbers=(2, 3)))
    with pytest.raises(dataclasses.FrozenInstanceError):
        episodes.seasons = ()  # ty: ignore[invalid-assignment] -- the test asserts the runtime refusal


def test_title_context_defaults_and_hashable() -> None:
    context = TitleContext("Series Title")
    assert context.aliases == ()
    assert context.preferred_shape is None
    assert hash(TitleContext("Show", ("Alias",))) == hash(TitleContext("Show", ("Alias",)))
    with pytest.raises(dataclasses.FrozenInstanceError):
        context.title = "Other"  # ty: ignore[invalid-assignment] -- the test asserts the runtime refusal


def test_title_context_rejects_unusable_caller_configuration() -> None:
    # A malformed release *name* never raises; a malformed context is a
    # programming error, so it fails at construction (ADR-0011 Decision 4).
    for blank in ("", "   ", "\t"):
        with pytest.raises(ValueError):
            TitleContext(blank)
    with pytest.raises(ValueError):
        TitleContext("Series Title", preferred_shape="not-a-shape")  # ty: ignore[invalid-argument-type] -- the test asserts the runtime refusal
    for shape in InterpretationShape:
        with pytest.raises(ValueError):
            TitleContext("Series Title", preferred_shape=shape.value)  # ty: ignore[invalid-argument-type] -- the test asserts the runtime refusal


def test_context_is_keyword_only_on_every_entry_point() -> None:
    context = TitleContext("Series")
    for call in (sp.parse, sp.parse_candidates, sp.parse_path, sp.parse_path_candidates):
        with pytest.raises(TypeError):
            call(_OVERLAPPING, context)  # ty: ignore[too-many-positional-arguments] -- the test asserts the runtime refusal


def test_parse_candidates_preserve_the_primary_interpretation() -> None:
    for name in (
        "Series.2009.416.HDTV-LOL",
        "Movie.Title.2019.1080p.BluRay-GROUP",
        "[Group] Show Name - 01 [720p].mkv",
        "THIS SHOULD NEVER PARSE",
        "",
    ):
        candidates = sp.parse_candidates(name)
        primary = sp.parse(name)
        assert (candidates[0] if candidates else None) == primary


def test_parse_candidates_preserve_movie_and_episode_interpretations() -> None:
    candidates = sp.parse_candidates("Series.2009.416.HDTV-LOL")

    assert candidates[0].title == "Series 2009"
    assert candidates[0].episodes is not None
    assert candidates[0].episodes.seasons == (4,)
    assert candidates[0].episodes.numbers == (16,)
    assert any(
        candidate.title == "Series" and candidate.year == 2009 and candidate.episodes is None
        for candidate in candidates
    )


def test_each_target_gets_its_own_view_of_an_overlapping_name() -> None:
    # Two library targets can claim this name. Each context is evaluated
    # independently; there is no globally ranked tuple across targets.
    neutral = sp.parse_candidates(_OVERLAPPING)
    episode_target = sp.parse_candidates(_OVERLAPPING, context=TitleContext("Series 2009"))
    movie_target = sp.parse_candidates(_OVERLAPPING, context=TitleContext("Series"))

    assert episode_target[0].episodes is not None
    assert episode_target[0].title == "Series 2009"
    assert movie_target[0].episodes is None
    assert movie_target[0].title == "Series"
    # One target's view cannot depend on another target having been asked.
    assert sp.parse_candidates(_OVERLAPPING, context=TitleContext("Series 2009")) == episode_target
    assert set(neutral) <= set(episode_target)
    assert set(neutral) <= set(movie_target)


def test_a_context_never_removes_a_neutral_interpretation() -> None:
    contexts = (
        TitleContext("Series"),
        TitleContext("Series 2009"),
        TitleContext("Unrelated Show"),
        TitleContext("Series", preferred_shape=InterpretationShape.UNNUMBERED),
        TitleContext("Series 2009", preferred_shape=InterpretationShape.DATED_EPISODE),
    )
    for name in (_OVERLAPPING, _NUMERIC_TITLE, _DOUBLE_NUMBERED):
        neutral = set(sp.parse_candidates(name))
        for context in contexts:
            assert neutral <= set(sp.parse_candidates(name, context=context)), (name, context)


def test_an_unmatched_context_parses_exactly_like_no_context() -> None:
    for name in (_OVERLAPPING, _NUMERIC_TITLE, _DOUBLE_NUMBERED):
        neutral = sp.parse_candidates(name)
        for context in (
            TitleContext("Unrelated Show"),
            TitleContext("Unrelated Show", aliases=("Something Else",)),
            TitleContext("Unrelated Show", preferred_shape=InterpretationShape.ABSOLUTE_EPISODE),
        ):
            assert sp.parse_candidates(name, context=context) == neutral, (name, context)
        assert sp.parse_candidates(name, context=None) == neutral


def test_a_context_title_protects_a_numeric_title_from_numbering_markers() -> None:
    # Neutral grammar consumes "3x3" as a season/episode marker before any
    # downstream matcher could see the title, so anchoring belongs in the
    # parser (ADR-0011 Context).
    neutral = sp.parse_candidates(_NUMERIC_TITLE)
    anchored = sp.parse_candidates(_NUMERIC_TITLE, context=TitleContext("3x3 Eyes"))

    assert neutral[0].title == ""
    assert anchored[0].title == "3x3 Eyes"
    assert anchored[0].episodes is not None
    assert anchored[0].episodes.absolute_numbers == (1,)
    assert set(neutral) <= set(anchored)
    # The anchor is the *source* span, not the caller's spelling.
    assert anchored[0].release_title.startswith("[Group] 3x3 Eyes")


def test_an_alias_anchors_the_same_target_as_its_canonical_title() -> None:
    by_title = sp.parse_candidates(_NUMERIC_TITLE, context=TitleContext("3x3 Eyes"))
    by_alias = sp.parse_candidates(
        _NUMERIC_TITLE, context=TitleContext("Sazan Eyes", aliases=("3x3 Eyes",))
    )
    assert by_alias == by_title


def test_alias_order_duplicates_and_blanks_do_not_affect_candidates() -> None:
    first = sp.parse_candidates(
        _OVERLAPPING,
        context=TitleContext("Series", aliases=("", "Series 2009", "series.2009", "Series")),
    )
    second = sp.parse_candidates(
        _OVERLAPPING, context=TitleContext("Series", aliases=("Series 2009",))
    )
    assert first == second


@pytest.mark.parametrize("shape", list(InterpretationShape))
@pytest.mark.parametrize(
    ("name", "target"),
    [
        (_OVERLAPPING, "Series"),
        (_NUMERIC_TITLE, "3x3 Eyes"),
        (_DOUBLE_NUMBERED, "Series Title"),
        (_DAILY, "Series Title"),
    ],
)
def test_every_shape_ranks_without_filtering(
    shape: InterpretationShape, name: str, target: str
) -> None:
    context = TitleContext(target, preferred_shape=shape)
    ranked = sp.parse_candidates(name, context=context)
    unshaped = sp.parse_candidates(name, context=TitleContext(target))

    # A shape is a ranking predicate: membership is identical either way.
    assert set(ranked) == set(unshaped)
    # When the target claims a reading of this shape, that reading is primary.
    claimed = [release for release in ranked if _claimed_by(release, context)]
    if any(_states_shape(release, shape) for release in claimed):
        assert _states_shape(ranked[0], shape)


def test_shape_promotes_a_structurally_justified_reading_of_the_target() -> None:
    context = TitleContext("Series Title")
    absolute_first = sp.parse_candidates(
        _DOUBLE_NUMBERED,
        context=dataclasses.replace(context, preferred_shape=InterpretationShape.ABSOLUTE_EPISODE),
    )
    unnumbered_first = sp.parse_candidates(
        _DOUBLE_NUMBERED,
        context=dataclasses.replace(context, preferred_shape=InterpretationShape.UNNUMBERED),
    )

    assert absolute_first[0].episodes is not None
    assert absolute_first[0].episodes.absolute_numbers == (1, 2)
    assert unnumbered_first[0].episodes is None


def test_a_shape_preference_cannot_promote_an_unclaimed_candidate() -> None:
    # The only unnumbered reading here is titled "Series", which this context
    # does not claim — so preferring UNNUMBERED must leave it where neutral
    # parsing put it (ADR-0011 Decision 4, shape locality).
    neutral = sp.parse_candidates(_OVERLAPPING)
    ranked = sp.parse_candidates(
        _OVERLAPPING,
        context=TitleContext("Series 2009", preferred_shape=InterpretationShape.UNNUMBERED),
    )
    assert ranked == neutral
    assert ranked[0].episodes is not None


def test_parse_path_candidates_preserve_primary_and_release_candidates() -> None:
    name = "Series.2009.416.HDTV-LOL.mkv"
    candidates = sp.parse_path_candidates(name)

    assert candidates[0] == sp.parse_path(name)
    assert {candidate.episodes is None for candidate in candidates} == {False, True}


def test_the_path_seam_takes_the_same_context_with_the_same_contract() -> None:
    path = "Series.2009.416.HDTV-LOL.mkv"
    neutral = sp.parse_path_candidates(path)
    movie_target = sp.parse_path_candidates(path, context=TitleContext("Series"))

    # Primary projection, monotonicity and unmatched-context neutrality hold
    # on the path seam exactly as they do on the name seam.
    assert movie_target[0] == sp.parse_path(path, context=TitleContext("Series"))
    assert movie_target[0].episodes is None
    assert set(neutral) <= set(movie_target)
    assert sp.parse_path_candidates(path, context=TitleContext("Unrelated Show")) == neutral
    # Folder context and title context compose without either being dropped.
    foldered = sp.parse_path_candidates(
        "Season 2/E05-06 - Episode Title HDTV-720p Proper", context=TitleContext("Total Series")
    )
    assert foldered[0].episodes is not None
    assert foldered[0].episodes.seasons == (2,)
    assert foldered[0].episodes.numbers == (5, 6)


def test_candidate_functions_are_total_for_bad_input() -> None:
    assert sp.parse_candidates("") == ()
    assert sp.parse_candidates("THIS SHOULD NEVER PARSE") == ()
    assert sp.parse_path_candidates("") == ()
    assert sp.parse_path_candidates("/") == ()


def test_language_values_are_stable_strings() -> None:
    assert Language.PORTUGUESE_BRAZIL.value == "portuguese-brazil"
    assert Language("portuguese-brazil") is Language.PORTUGUESE_BRAZIL


def test_normalize_title() -> None:
    assert sp.normalize_title("The Show") == "theshow"
    assert sp.normalize_title("Parler à") == "parlera"


def test_normalize_episode_title() -> None:
    assert sp.normalize_episode_title("Episode (1)") == "episode"


def test_parse_release_group() -> None:
    assert sp.parse_release_group("Show.S01E01.720p.HDTV.x264-GROUP") == "GROUP"
    assert sp.parse_release_group("[Anime-Koi] Show - 01 [h264-720p]") == "Anime-Koi"
    assert sp.parse_release_group("Show S01E01 720p HDTV x264 GROUP") is None


def test_parse_series_name_is_total() -> None:
    assert sp.parse_series_name("Series.S03E14.720p.HDTV.X264-DIMENSION") == "series"
    # names parse() does not turn into a release still yield a key —
    # the raw name is cleaned instead
    assert sp.parse_series_name("Bad Format") == "badformat"
    assert sp.parse_series_name("Series of the Day") == "seriesday"
    assert sp.parse_series_name("") == ""


def test_parse_path_falls_back_to_the_folder() -> None:
    # the file name alone is unreadable; the folder is the release name
    release = sp.parse_path(r"E:\tv\Series.Title.S01E01.720p.HDTV\garbagefilename.avi")
    assert release is not None and release.episodes is not None
    assert release.episodes.seasons == (1,)
    assert release.episodes.numbers == (1,)


def test_parse_path_takes_the_season_from_a_season_folder() -> None:
    release = sp.parse_path("Season 2/E05-06 - Episode Title HDTV-720p Proper")
    assert release is not None and release.episodes is not None
    assert release.episodes.seasons == (2,)
    assert release.episodes.numbers == (5, 6)


def test_parse_path_release_title_drops_the_extension() -> None:
    release = sp.parse_path("Series.S01E02.Chained.Title.mkv")
    assert release is not None
    assert release.release_title == "Series.S01E02.Chained.Title"


def test_parse_path_accepts_garbage_without_raising() -> None:
    assert sp.parse_path("") is None
    assert sp.parse_path("/") is None
    assert sp.parse_path(r"C:\tmp\THIS SHOULD NEVER PARSE") is None


def test_scene_name_predicates_agree() -> None:
    scene = "Series.Title.S04E17.720p.HDTV.X264-DIMENSION"
    assert sp.is_scene_name(scene)
    assert sp.parse_scene_name(scene) == scene
    # a user-renamed file is not a scene name, and states no scene name either
    assert not sp.is_scene_name("S08E05 - Virtual In-Stanity [WEBDL-720p]")
    assert sp.parse_scene_name("S08E05 - Virtual In-Stanity [WEBDL-720p]") is None
    assert sp.parse_scene_name("") is None


def test_parse_scene_name_drops_delivery_decorations() -> None:
    assert sp.parse_scene_name("Series.Title.S04E17.720p.HDTV.X264-DIMENSION.nzb") == (
        "Series.Title.S04E17.720p.HDTV.X264-DIMENSION"
    )
    assert sp.parse_scene_name("Series.Title.S04E17.720p.HDTV.X264-DIMENSION_") == (
        "Series.Title.S04E17.720p.HDTV.X264-DIMENSION"
    )


def test_is_possible_special_episode() -> None:
    assert sp.is_possible_special_episode("Title.the.Series.S05.Special.HDTV.x264-2HD")
    # the E00 slot, even without the word
    assert sp.is_possible_special_episode("Title.the.Series.S11E00.Carol.720p.HDTV-FieldOfView")
    # a series *called* Special is not one
    assert not sp.is_possible_special_episode("Big.Special.Show.S05.HDTV.x264-2HD")
    assert not sp.is_possible_special_episode("Series.Title.S04E17.720p.HDTV.X264-DIMENSION")
    assert not sp.is_possible_special_episode("")


def test_parse_never_raises_on_glued_resolution_and_short_language_code() -> None:
    # Regression: the language tokenizer once split the folded and the
    # original-case token lists with a case-sensitive pattern, so a glued
    # ``1080PZZZ`` desynchronized them and a following two-letter code
    # (``FR``) indexed out of range.
    release = sp.parse("Series.Title.S01E01.1080PZZZ.FR")
    assert release is not None
    assert Language.FRENCH in release.languages


def test_parse_languages_detects_every_czech_alias() -> None:
    # Regression: a duplicate ``Language.CZECH`` key in the alias-table dict
    # literal silently discarded the real aliases; only ``cz`` survived.
    for token in ("CZECH", "CZE", "CES", "CS", "CZ"):
        assert sp.parse_languages(f"Movie.Title.2019.{token}.1080p.BluRay-GRP") == (
            Language.CZECH,
        ), token


def test_parse_languages_does_not_match_ukr_or_pt_br_inside_title() -> None:
    """``ukr`` and ``pt-br`` must only match post-title word boundaries."""

    assert sp.parse_languages("Ukraine.on.Fire.2016.1080p.WEB-DL.x264-GROUP") == (Language.UNKNOWN,)
    assert sp.parse_languages("Ukraine.on.Fire.2016.1080p.FRENCH.Sub.WEB-DL.x264-GRP") == (
        Language.FRENCH,
    )
    assert sp.parse_languages("Concept-Bridge.2020.1080p.WEB-DL.x264-GRP") == (Language.UNKNOWN,)
    assert sp.parse_languages("Pt-Br.Story.2020.1080p.WEB-DL.x264-GRP") == (Language.UNKNOWN,)
    assert sp.parse_languages("Movie.Title.2020.1080p.WEB-DL.2xUkr.Eng-GRP") == (
        Language.UKRAINIAN,
        Language.ENGLISH,
    )
    assert sp.parse_languages("Movie.Title.2020.1080p.WEB-DL.pt-BR.ENG-GRP") == (
        Language.PORTUGUESE_BRAZIL,
        Language.ENGLISH,
    )


def test_parse_is_not_quadratic_on_adversarial_edition_runs() -> None:
    # Regression: an ambiguous alternation in the edition-run regex made
    # parse() backtrack exponentially (~2s at 20 repeated terms, hours at 28).
    import time

    start = time.perf_counter()
    assert sp.parse("Movie" + ".directors" * 40 + "!.2019.1080p.BluRay-GRP") is not None
    assert time.perf_counter() - start < 1.0


def test_release_hash_is_none_when_absent() -> None:
    # Regression: the anime path returned "" where every other path says None.
    release = sp.parse("[HorribleSubs] Anime Show - 12 [720p].mkv")
    assert release is not None
    assert release.release_hash is None


def test_normalize_imdb_id() -> None:
    assert sp.normalize_imdb_id("tt0120689") == "tt0120689"
    assert sp.normalize_imdb_id("123") == "tt0000123"
    assert sp.normalize_imdb_id("asfd") is None


def test_parse_quality_never_returns_none_for_garbage() -> None:
    quality = sp.parse_quality("!!!")
    assert quality.source is Source.UNKNOWN
    assert quality.resolution is Resolution.UNKNOWN
    assert quality.revision == Revision()


def test_parse_quality_reports_detection_source() -> None:
    from_name = sp.parse_quality("Show.S01E01.720p.HDTV.x264-GROUP")
    assert from_name.source is Source.TV
    assert from_name.resolution is Resolution.R720
    assert from_name.source_detection is sp.Detection.NAME
    assert from_name.resolution_detection is sp.Detection.NAME

    from_extension = sp.parse_quality("Show.S01E01.mkv")
    assert from_extension.resolution is Resolution.R720
    assert from_extension.resolution_detection is sp.Detection.EXTENSION


@pytest.mark.parametrize("title", ["최애의 사원", "進撃の巨人", "Преступление"])
def test_non_latin_title_keys_preserve_identity(title: str) -> None:
    expected = "".join(character for character in title.casefold() if character.isalnum())
    assert sp.normalize_title(title) == expected
    release = sp.parse(f"{title}.S01E02.1080p.WEB-DL.x264-GRP")
    assert release is not None
    assert release.normalized_title == expected
    assert sp.normalize_title(title) != sp.normalize_title("다른 드라마")


@pytest.mark.parametrize(
    ("title", "key"),
    [
        ("Series Title Of", "seriestitleof"),
        ("Title the Series The", "titleseriesthe"),
        ("Series of the Day", "seriesday"),
        ("3%", "3percent"),
        ("Hveðrungr", "hvedrungr"),
    ],
)
def test_a_release_and_a_library_title_share_one_key(title: str, key: str) -> None:
    """The key of a parsed release is the key ``normalize_title``
    gives its title, so a caller comparing the two compares like with like."""
    assert sp.normalize_title(title) == key
    assert sp.parse_series_name(title) == key
    release = sp.parse(f"{title.replace(' ', '.')}.S01E02.1080p.WEB-DL.x264-GRP")
    assert release is not None
    assert release.title == title
    assert release.normalized_title == key
    assert sp.parse_series_name(release.release_title) == key


@pytest.mark.parametrize("plain,marked", [("か", "が"), ("は", "ば"), ("ก", "ก่")])
def test_non_latin_significant_marks_distinguish_titles(plain: str, marked: str) -> None:
    assert sp.normalize_title(plain) != sp.normalize_title(marked)
    plain_release = sp.parse(f"{plain}.S01E01.1080p.WEB-DL")
    marked_release = sp.parse(f"{marked}.S01E01.1080p.WEB-DL")
    assert plain_release is not None and marked_release is not None
    assert plain_release.normalized_title != marked_release.normalized_title
    assert sp.normalize_title("が") == sp.normalize_title("か\u3099")
    assert sp.normalize_title("Café") == sp.normalize_title("Cafe")
    assert sp.normalize_title("\u0301") == ""


@pytest.mark.parametrize(
    "marked,plain",
    [("Άλφα", "Αλφα"), ("Ёлки", "Елки"), ("Мой Бой", "Мои Бои"), ("مُسَلسَل", "مسلسل")],
)
def test_optional_non_latin_marks_fold_like_latin_accents(marked: str, plain: str) -> None:
    assert sp.normalize_title(marked) == sp.normalize_title(plain)


@pytest.mark.parametrize(
    "file_name,language,tags",
    [
        ("Show.S01E01.720p.en.srt", Language.ENGLISH, ()),
        ("Show.S01E01.en.forced.srt", Language.ENGLISH, ("forced",)),
        ("Show.S01E01.forced.eng.sdh.ass", Language.ENGLISH, ("forced", "sdh")),
        ("Movie.2020.fre.vtt", Language.FRENCH, ()),
        ("Movie.2020.hr.srt", Language.CROATIAN, ()),
        ("Subs/2_English.srt", Language.ENGLISH, ()),
        ("Subs\\Spanish (Latino).srt", Language.SPANISH_LATINO, ()),
        # The trailing code is the language even when it names none, as
        # upstream's regex returns Unknown without trying the names.
        ("Show.S01E01.WEB-DL.srt", Language.UNKNOWN, ()),
        ("Show.S01E01.srt", Language.UNKNOWN, ()),
    ],
)
def test_basic_subtitle_reads_the_trailing_language_and_tags(
    file_name: str, language: Language, tags: tuple[str, ...]
) -> None:
    info = sp.parse_basic_subtitle(file_name)
    assert info.language is language
    assert info.tags == tags
    assert info.title is None


@pytest.mark.parametrize(
    "code,language",
    [
        ("fr", Language.FRENCH),
        ("de", Language.GERMAN),
        ("ger", Language.GERMAN),
        ("pt-BR", Language.PORTUGUESE_BRAZIL),
        # Alternate codes match without case, as every other code does.
        ("CN", Language.CHINESE),
        ("KHK", Language.MONGOLIAN),
        ("es-MX", Language.SPANISH_LATINO),
        ("nl", Language.DUTCH),
        ("sr", Language.SERBIAN),
        ("fr-CA", None),
        ("xx", None),
    ],
)
def test_iso_codes_resolve_as_upstreams_table(code: str, language: Language | None) -> None:
    assert Language.from_iso639(code) is language


def test_iso639_1_names_each_tabled_language_once() -> None:
    assert Language.ENGLISH.iso639_1 == "en"
    assert Language.PORTUGUESE_BRAZIL.iso639_1 == "pt"
    assert Language.FLEMISH.iso639_1 == "nl"
    assert Language.UNKNOWN.iso639_1 is None
    assert Language.ORIGINAL.iso639_1 is None
    for language in Language:
        code = language.iso639_1
        if code is not None:
            assert Language.from_iso639(code) is not None


def test_iso639_2_names_each_tabled_language_once() -> None:
    assert Language.ENGLISH.iso639_2 == "eng"
    assert Language.GERMAN.iso639_2 == "deu"
    assert Language.FRENCH.iso639_2 == "fra"
    assert Language.PORTUGUESE_BRAZIL.iso639_2 == "por"
    assert Language.FLEMISH.iso639_2 == "nld"
    assert Language.UNKNOWN.iso639_2 is None
    assert Language.ORIGINAL.iso639_2 is None
    for language in Language:
        code = language.iso639_2
        if code is not None:
            assert len(code) == 3
            assert Language.from_iso639(code) is not None


def test_parse_season_title_reads_a_season_named_by_its_title() -> None:
    release = sp.parse_season_title("[Group] Series Title Curse (BD 1080p) [ABCD1234].mkv")
    assert release is not None
    assert release.release_title == "[Group] Series Title Curse (BD 1080p) [ABCD1234]"
    assert release.title == "Series Title Curse"
    assert release.title_without_year == "Series Title Curse"
    assert release.normalized_title == "seriestitlecurse"
    assert release.release_group == "Group"
    assert release.quality.resolution is Resolution.R1080
    assert release.all_titles == ()
    assert release.year is None
    assert release.episodes == Episodes(is_full_season=True, is_season_title=True)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "   ",
        "[Group] Series Title Curse {BD 1080p",
        "[Group] Series Title Curse [OVD]",
        "[Group] Series Title Curse ova 1080p",
        # Extras upstream would read as the season itself.
        "[Group] Series Title Curse [Movie] [1080p]",
        "[Group] Series Title Curse [SP01]",
        "[Group] Series Title Curse [NCED01]",
        "[Group] Series Title Curse [PV]",
        "[Group] Series Title Curse [Menu]",
        "[Group] Series Title Curse [Recap]",
        "[Group] Series Title Curse [Extras] [BD]",
        "[Group] Series Title Curse [Bonus]",
        "[Group] Series Title Curse (Vol. 1) [BD 1080p]",
    ],
)
def test_parse_season_title_refuses_extras_and_leftover_brackets(name: str) -> None:
    assert sp.parse_season_title(name) is None


@pytest.mark.parametrize(
    ("name", "title"),
    [
        ("[Group] Series Title Bonus Stage (BD 1080p)", "Series Title Bonus Stage"),
        ("[Group] Series Title Vol. 2 (BD 1080p)", "Series Title Vol. 2"),
    ],
)
def test_a_season_whose_own_title_has_an_extras_word_is_read(name: str, title: str) -> None:
    """Only bracketed metadata, which comes off before matching, is
    refused for an extras word; in the title a library season states it."""

    release = sp.parse_season_title(name)
    assert release is not None
    assert release.title == title


def test_parse_season_title_reads_extra_words_only_as_whole_words() -> None:
    release = sp.parse_season_title("[Group] Specialists Novaland (BD 1080p)")
    assert release is not None
    assert release.title == "Specialists Novaland"


def test_a_season_title_is_never_a_candidate() -> None:
    name = "[Group] Series Title Curse (BD 1080p)"
    assert sp.parse_season_title(name) is not None
    assert sp.parse_candidates(name) == ()
    for release in sp.parse_candidates("[Group] Series Title - 05 (1080p)"):
        assert release.episodes is not None
        assert not release.episodes.is_season_title
