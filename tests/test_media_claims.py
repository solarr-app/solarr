from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from solarr.media import (
    DEFAULT_VIDEO_READER,
    ClaimCoordinator,
    EpisodeRecord,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
    ReleaseReader,
    ReleaseReading,
    TargetEvaluation,
    TargetProvenance,
    TitleAlias,
    TvModule,
    TvRecord,
)
from solarr_parser import (
    Episodes,
    InterpretationShape,
    ParsedRelease,
    TitleContext,
    normalize_title,
)

from .conftest import calls_of


class BrokenModule:
    """Deliberately violates one module contract for coordinator boundary tests."""

    def __init__(self, violation: str) -> None:
        self.violation = violation
        self.target = target("broken", "target")
        self.first = MediaItem(self.target, "first")
        self.second = MediaItem(self.target, "second")

    def targets(self) -> tuple[LibraryTarget, ...]:
        return (self.target,)

    @property
    def owner(self) -> str:
        return "broken"

    @property
    def reader(self) -> ReleaseReader:
        return DEFAULT_VIDEO_READER

    def possible_targets(
        self, release_value: str, neutral: tuple[ReleaseReading, ...]
    ) -> tuple[LibraryTarget, ...]:
        del release_value, neutral
        if self.violation == "duplicate-target":
            return (self.target, self.target)
        if self.violation == "foreign-target":
            return (target("elsewhere", "target"),)
        return (self.target,)

    def parser_context(self, target: LibraryTarget) -> TitleContext:
        assert target == self.target
        return TitleContext("Release")

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
        assert target == self.target
        return (self.first, self.second)

    def claims(
        self,
        evaluation: TargetEvaluation,
        interpretations: tuple[ReleaseReading, ...],
    ) -> frozenset[MediaClaim]:
        interpretation = interpretations[0]
        claim_target = evaluation.target
        claim_interpretation = interpretation
        items = (self.first,)
        if self.violation == "claim-target":
            claim_target = target("broken", "other")
        elif self.violation == "interpretation":
            claim_interpretation = replace(interpretation, release_title="not-in-view")
        elif self.violation == "empty-items":
            items = ()
        elif self.violation == "duplicate-items":
            items = (self.first, self.first)
        elif self.violation == "foreign-item":
            items = (item("broken", "other", "item"),)
        elif self.violation == "outside-expansion":
            items = (MediaItem(self.target, "outside"),)
        first = MediaClaim(claim_target, claim_interpretation, items)
        if self.violation == "two-claims":
            return frozenset((first, MediaClaim(claim_target, interpretation, (self.second,))))
        return frozenset((first,))

    def select(
        self, target: LibraryTarget, claims: frozenset[MediaClaim]
    ) -> tuple[MediaClaim, ...]:
        del target
        return tuple(claims)


class FakeModule:
    """A third media owner, implemented independently of the movie and TV modules."""

    title = "Shared Title"

    @property
    def owner(self) -> str:
        return "test"

    @property
    def reader(self) -> ReleaseReader:
        return DEFAULT_VIDEO_READER

    def __init__(self) -> None:
        self.target = target(self.owner, "shared-title")
        self.media_item = MediaItem(self.target, "only-item")

    def targets(self) -> tuple[LibraryTarget, ...]:
        return (self.target,)

    def possible_targets(
        self, release_value: str, neutral: tuple[ReleaseReading, ...]
    ) -> tuple[LibraryTarget, ...]:
        del release_value
        return (
            (self.target,)
            if any(
                isinstance(item.detail, ParsedRelease) and item.detail.title == self.title
                for item in neutral
            )
            else ()
        )

    def parser_context(self, target: LibraryTarget) -> TitleContext:
        assert target == self.target
        return TitleContext(self.title)

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
        assert target == self.target
        return (self.media_item,)

    def claims(
        self,
        evaluation: TargetEvaluation,
        interpretations: tuple[ReleaseReading, ...],
    ) -> frozenset[MediaClaim]:
        match = next(
            (
                item
                for item in interpretations
                if isinstance(item.detail, ParsedRelease) and item.detail.title == self.title
            ),
            None,
        )
        if match is None:
            return frozenset()
        return frozenset((MediaClaim(evaluation.target, match, (self.media_item,)),))

    def select(
        self, target: LibraryTarget, claims: frozenset[MediaClaim]
    ) -> tuple[MediaClaim, ...]:
        del target
        return tuple(claims)


def target(owner: str, key: str) -> LibraryTarget:
    return LibraryTarget(owner, key)


def item(owner: str, target_key: str, item_key: str) -> MediaItem:
    return MediaItem(target(owner, target_key), item_key)


def movie_record(
    key: str,
    title: str,
    year: int,
    *,
    aliases: tuple[str, ...] = (),
    editions: tuple[MovieEdition, ...] | None = None,
) -> MovieRecord:
    movie_target = target("movie", key)
    return MovieRecord(
        movie_target,
        title,
        aliases,
        year,
        editions
        if editions is not None
        else (MovieEdition(MediaItem(movie_target, "default"), is_default=True),),
    )


def episode(
    series: LibraryTarget,
    season: int,
    number: int,
    *,
    absolute: tuple[int, ...] = (),
    air_date: date | None = None,
    daily_part: int = 0,
) -> EpisodeRecord:
    return EpisodeRecord(
        MediaItem(series, f"s{season:02}e{number:02}"),
        season,
        number,
        absolute_numbers=absolute,
        air_date=air_date,
        daily_part=daily_part,
    )


def only_items(claims: frozenset[MediaClaim]) -> set[tuple[str, ...]]:
    return {tuple(media_item.key for media_item in claim.items) for claim in claims}


def test_common_values_reject_blank_identity_parts() -> None:
    with pytest.raises(ValueError, match="owner"):
        LibraryTarget(" ", "key")
    with pytest.raises(ValueError, match="key"):
        LibraryTarget("tv", "")
    with pytest.raises(ValueError, match="key"):
        MediaItem(target("tv", "show"), " ")


def test_numeric_anime_title_uses_context_and_rejects_titleless_sibling() -> None:
    series = target("tv", "3x3-eyes")
    module = TvModule(
        "tv",
        (
            TvRecord(
                series,
                "3x3 Eyes",
                (),
                (
                    episode(series, 1, 4, absolute=(5,)),
                    episode(series, 3, 3),
                ),
                InterpretationShape.ABSOLUTE_EPISODE,
            ),
        ),
    )

    claims = ClaimCoordinator((module,)).resolve("[Group] 3x3 Eyes - 05 [720p].mkv")

    assert only_items(claims) == {("s01e04",)}
    assert all(claim.interpretation.title == "3x3 Eyes" for claim in claims)


def test_season_scoped_alias_constrains_absolute_locator() -> None:
    series = target("tv", "jojos-bizarre-adventure")
    module = TvModule(
        "tv",
        (
            TvRecord(
                series,
                "JoJo's Bizarre Adventure",
                (TitleAlias("Diamond is Unbreakable", season=4),),
                (
                    episode(series, 1, 1, absolute=(1,)),
                    episode(series, 4, 1, absolute=(1,)),
                ),
                InterpretationShape.ABSOLUTE_EPISODE,
            ),
        ),
    )

    claims = ClaimCoordinator((module,)).resolve("[Group] Diamond is Unbreakable - 01 [720p].mkv")

    assert only_items(claims) == {("s04e01",)}


def _black_clover_module(aliases: tuple[TitleAlias, ...] = ()) -> TvModule:
    """TVDB numbering: season 2 restarts at episode 1 and continues absolute 171."""

    series = target("tv", "black-clover")
    return TvModule(
        "tv",
        (
            TvRecord(
                series,
                "Black Clover",
                aliases,
                (
                    episode(series, 1, 1, absolute=(1,)),
                    episode(series, 1, 2, absolute=(2,)),
                    episode(series, 2, 1, absolute=(171,)),
                    episode(series, 2, 2, absolute=(172,)),
                ),
                InterpretationShape.ABSOLUTE_EPISODE,
            ),
        ),
    )


ERAI_SECOND_SEASON = (
    "[Erai-raws] Black Clover 2nd Season - 02 [1080p CR WEB-DL AVC AAC][ABCD1234].mkv"
)


def test_an_anime_season_ordinal_reads_the_number_within_that_season() -> None:
    """Sonarr maps `Black Clover 2nd Season - 02` to S02E02, never S01E02."""

    module = _black_clover_module()
    series = target("tv", "black-clover")
    coordinator = ClaimCoordinator((module,))

    # RSS and search resolve the bare name; manual import also the series folder.
    assert only_items(coordinator.resolve(ERAI_SECOND_SEASON)) == {("s02e02",)}
    scoped = coordinator.resolve_path(f"Black Clover/{ERAI_SECOND_SEASON}", scope=(series,))
    assert only_items(scoped) == {("s02e02",)}


def test_a_season_above_one_reads_an_anime_number_as_its_episode_then_as_absolute() -> None:
    """Upstream `GetAnimeEpisodes`: `Title Season 2 - 02` is S02E02, and a number
    that season does not have falls back to the absolute number."""

    module = _black_clover_module()
    series = target("tv", "black-clover")
    coordinator = ClaimCoordinator((module,))

    claims = coordinator.resolve("[SubsPlease] Black Clover Season 2 - 02 (1080p) [ABCD1234].mkv")
    assert [claim.items[0].key for claim in module.select(series, claims)][:1] == ["s02e02"]
    assert ("s01e02",) not in only_items(claims)

    fallback = coordinator.resolve(
        "[SubsPlease] Black Clover Season 2 - 171 (1080p) [ABCD1234].mkv"
    )
    assert ("s02e01",) in only_items(fallback)

    # Season 1 stays absolute, as upstream only reads a season above 1.
    first = coordinator.resolve("[SubsPlease] Black Clover Season 1 - 02 (1080p) [ABCD1234].mkv")
    assert ("s01e02",) in only_items(first)


def test_an_anime_season_token_reads_the_number_within_that_season() -> None:
    """`Black Clover S2 - 02` is S02E02 for RSS, search and a pack's file,
    never seasons 2-2 or a season-2 pack; upstream reads `Title S2` through a
    scene mapping for that title."""

    module = _black_clover_module()
    series = target("tv", "black-clover")
    coordinator = ClaimCoordinator((module,))
    name = "[Erai-raws] Black Clover S2 - 02 [1080p CR WEB-DL AVC AAC][ABCD1234].mkv"

    assert only_items(coordinator.resolve(name)) == {("s02e02",)}
    assert only_items(coordinator.resolve_path(f"Season 2/{name}", scope=(series,))) == {
        ("s02e02",)
    }
    # A number season 2 does not have is the absolute number, as for `2nd Season`.
    absolute = coordinator.resolve("[Erai-raws] Black Clover S2 - 171 [1080p][ABCD1234].mkv")
    assert only_items(absolute) == {("s02e01",)}


def test_a_season_scoped_alias_reads_the_number_as_that_seasons_episode() -> None:
    """Upstream's scene season: the mapped season's episode before any absolute."""

    module = _black_clover_module((TitleAlias("Black Clover 2nd Season", season=2),))

    assert only_items(ClaimCoordinator((module,)).resolve(ERAI_SECOND_SEASON)) == {("s02e02",)}


def test_an_ordinal_season_range_reads_every_number_within_that_season() -> None:
    claims = ClaimCoordinator((_black_clover_module(),)).resolve(
        "[Erai-raws] Black Clover 2nd Season - 01-02 [1080p][ABCD1234].mkv"
    )

    assert only_items(claims) == {("s02e01", "s02e02")}


def test_an_ordinal_title_bound_elsewhere_is_matched_by_its_exact_title_first() -> None:
    """Upstream finds the series by its exact title before anything shorter: a
    `Black Clover 2nd Season` series, or another series' alias, keeps the release
    to itself instead of sharing it with `Black Clover` season 2."""

    sequel = target("tv", "black-clover-2")
    sequel_episodes = (episode(sequel, 1, 2, absolute=(2,)),)
    for title, aliases in (
        ("Black Clover 2nd Season", ()),
        ("Other Name", (TitleAlias("Black Clover 2nd Season"),)),
    ):
        series = target("tv", "black-clover")
        module = TvModule(
            "tv",
            (
                TvRecord(
                    series,
                    "Black Clover",
                    (),
                    (
                        episode(series, 1, 2, absolute=(2,)),
                        episode(series, 2, 2, absolute=(172,)),
                    ),
                    InterpretationShape.ABSOLUTE_EPISODE,
                ),
                TvRecord(
                    sequel, title, aliases, sequel_episodes, InterpretationShape.ABSOLUTE_EPISODE
                ),
            ),
        )

        claims = ClaimCoordinator((module,)).resolve(ERAI_SECOND_SEASON)

        assert {(claim.target, claim.items[0].key) for claim in claims} == {(sequel, "s01e02")}


def test_an_unseasoned_ordinal_alias_of_the_series_is_its_exact_title() -> None:
    """An alias without a season is upstream's scene mapping without a scene
    season: the number stays absolute, and the shorter `Black Clover` reading
    with season 2 does not compete with it."""

    module = _black_clover_module((TitleAlias("Black Clover 2nd Season"),))

    assert only_items(ClaimCoordinator((module,)).resolve(ERAI_SECOND_SEASON)) == {("s01e02",)}


def test_a_season_scoped_alias_reads_a_continuing_absolute_number_as_an_episode() -> None:
    """Trade-off pinned (D-17): without XEM, `Alias - 13` under a season-2
    alias is S02E13, as upstream's `FindEpisode(series, 2, 13)` reads it, even
    where season 2 continues the absolute count at 13."""

    series = target("tv", "shingeki")
    episodes = tuple(episode(series, 1, number, absolute=(number,)) for number in range(1, 13))
    episodes += tuple(
        episode(series, 2, number, absolute=(12 + number,)) for number in range(1, 25)
    )
    module = TvModule(
        "tv",
        (
            TvRecord(
                series,
                "Shingeki",
                (TitleAlias("Shingeki S2 Alias", season=2),),
                episodes,
                InterpretationShape.ABSOLUTE_EPISODE,
            ),
        ),
    )
    coordinator = ClaimCoordinator((module,))

    assert only_items(coordinator.resolve("[Group] Shingeki S2 Alias - 13 [720p].mkv")) == {
        ("s02e13",)
    }
    # A number the season does not have is still its absolute number.
    assert only_items(coordinator.resolve("[Group] Shingeki S2 Alias - 36 [720p].mkv")) == {
        ("s02e24",)
    }


def _one_piece_module(preferred: InterpretationShape | None) -> TvModule:
    series = target("tv", "one-piece")
    return TvModule(
        "tv",
        (
            TvRecord(
                series,
                "One Piece",
                (),
                (
                    episode(series, 11, 74),
                    episode(series, 23, 19, absolute=(1174,)),
                ),
                preferred,
            ),
        ),
    )


def test_selection_follows_the_preferred_shape() -> None:
    """`One Piece - 1174` claims both S11E74 and the absolute reading; the
    record's preference decides which reading leads (ADR-0023)."""

    series = target("tv", "one-piece")
    release = "[Group] One Piece - 1174 [1080p].mkv"

    anime = _one_piece_module(InterpretationShape.ABSOLUTE_EPISODE)
    claims = ClaimCoordinator((anime,)).resolve(release)
    assert {tuple(item.key for item in claim.items) for claim in claims} == {
        ("s11e74",),
        ("s23e19",),
    }
    selected = anime.select(series, claims)
    assert [tuple(item.key for item in claim.items) for claim in selected] == [
        ("s23e19",),
        ("s11e74",),
    ]

    # Without a declared preference, the season-episode reading leads.
    standard = _one_piece_module(None)
    claims = ClaimCoordinator((standard,)).resolve(release)
    selected = standard.select(series, claims)
    assert [tuple(item.key for item in claim.items) for claim in selected] == [
        ("s11e74",),
        ("s23e19",),
    ]


def test_movie_selection_prefers_a_named_edition_over_the_default() -> None:
    movie = target("movie", "blade-runner")
    theatrical = MovieEdition(MediaItem(movie, "theatrical"), is_default=True)
    directors = MovieEdition(MediaItem(movie, "directors-cut"), ("Director's Cut",))
    module = MovieModule(
        "movie",
        (MovieRecord(movie, "Blade Runner", (), 1982, (theatrical, directors)),),
    )

    claims = ClaimCoordinator((module,)).resolve(
        "Blade.Runner.1982.Directors.Cut.1080p.BluRay-GROUP"
    )
    reading = next(iter(claims)).reading
    both = frozenset(
        (
            MediaClaim(movie, reading, (theatrical.item,)),
            MediaClaim(movie, reading, (directors.item,)),
        )
    )

    assert [tuple(item.key for item in claim.items) for claim in module.select(movie, both)] == [
        ("directors-cut",),
        ("theatrical",),
    ]


def test_episodes_sharing_an_air_date_store_and_only_lose_that_dated_lookup() -> None:
    series = target("tv", "breaking-bad")
    minisodes = tuple(
        episode(series, 0, number, air_date=date(2009, 2, 17)) for number in range(1, 6)
    )
    finale = episode(series, 5, 16, air_date=date(2013, 9, 29))
    module = TvModule("tv", (TvRecord(series, "Breaking Bad", (), (*minisodes, finale)),))
    evaluation = TargetEvaluation(series, TargetProvenance.SCOPED)
    base = ParsedRelease("x", "Breaking Bad", "Breaking Bad", "breaking bad")
    shared = DEFAULT_VIDEO_READER.wrap(replace(base, episodes=Episodes(air_date=date(2009, 2, 17))))
    unique = DEFAULT_VIDEO_READER.wrap(replace(base, episodes=Episodes(air_date=date(2013, 9, 29))))
    numbered = DEFAULT_VIDEO_READER.wrap(
        replace(base, episodes=Episodes(seasons=(0,), numbers=(2,)))
    )

    assert not module.claims(evaluation, (shared,))
    assert only_items(module.claims(evaluation, (unique,))) == {("s05e16",)}
    assert only_items(module.claims(evaluation, (numbered,))) == {("s00e02",)}


def test_daily_part_still_separates_two_episodes_sharing_an_air_date() -> None:
    series = target("tv", "parts")
    first = episode(series, 20, 1, air_date=date(2015, 9, 7), daily_part=1)
    second = episode(series, 20, 2, air_date=date(2015, 9, 7), daily_part=2)
    module = TvModule("tv", (TvRecord(series, "Parts", (), (first, second)),))
    evaluation = TargetEvaluation(series, TargetProvenance.SCOPED)
    base = ParsedRelease("x", "Parts", "Parts", "parts")

    for part, key in ((1, "s20e01"), (2, "s20e02")):
        interpretation = DEFAULT_VIDEO_READER.wrap(
            replace(base, episodes=Episodes(air_date=date(2015, 9, 7), daily_part=part))
        )
        assert only_items(module.claims(evaluation, (interpretation,))) == {(key,)}


@pytest.mark.parametrize(
    ("ahead", "refusal"),
    [
        (2, None),
        # Upstream's limit: an early release up to 14 days ahead is real.
        (14, None),
        (15, "dated 2026-12-12, more than 14 days ahead: read as a misparsed name"),
    ],
)
def test_a_daily_release_dated_weeks_ahead_is_refused_as_a_misparse(
    ahead: int, refusal: str | None
) -> None:
    """Upstream's parser reads no air date over 14 days after today."""

    today = date(2026, 11, 27)
    aired = today + timedelta(days=ahead)
    series = target("tv", "late-show")
    show = episode(series, 2026, 1, air_date=aired)
    module = TvModule("tv", (TvRecord(series, "Late Show", (), (show,)),))
    evaluation = TargetEvaluation(series, TargetProvenance.SCOPED)
    interpretation = DEFAULT_VIDEO_READER.wrap(
        replace(
            ParsedRelease("x", "Late Show", "Late Show", "lateshow"),
            episodes=Episodes(air_date=aired),
        )
    )

    (claim,) = module.claims(evaluation, (interpretation,))

    assert module.claim_refusal(claim, frozenset(claim.items), today) == refusal


def test_third_media_module_resolves_without_coordinator_changes() -> None:
    coordinator = ClaimCoordinator(
        (
            MovieModule("movie", (movie_record("shared-title", "Shared Title", 2024),)),
            FakeModule(),
        )
    )

    claims = coordinator.resolve("Shared.Title.2024.1080p.WEB-DL-GROUP")

    assert {(claim.target.owner, claim.items[0].key) for claim in claims} == {
        ("movie", "default"),
        ("test", "only-item"),
    }


def test_nonempty_scope_is_exact_deduplicated_and_requires_registered_owner() -> None:
    series = target("tv", "show")
    module = TvModule("tv", (TvRecord(series, "Show", (), (episode(series, 1, 1),)),))
    coordinator = ClaimCoordinator((module,))

    assert coordinator.resolve("Show.S01E01", scope=(series, series))
    with pytest.raises(LookupError, match="unregistered"):
        coordinator.resolve("anything", scope=(target("missing", "key"),))


def test_module_catalog_validation_rejects_ambiguous_and_foreign_data() -> None:
    movie = target("movie", "movie")
    duplicate_aliases = (
        MovieEdition(MediaItem(movie, "one"), ("Final Cut",), is_default=True),
        MovieEdition(MediaItem(movie, "two"), ("Final.Cut",)),
    )
    with pytest.raises(ValueError, match="ambiguous edition"):
        MovieModule("movie", (MovieRecord(movie, "Movie", (), 2024, duplicate_aliases),))
    with pytest.raises(ValueError, match="ambiguous title"):
        MovieModule(
            "movie",
            (MovieRecord(movie, "Movie.Title", ("Movie Title",), 2024, duplicate_aliases[:1]),),
        )

    series = target("tv", "show")
    duplicate_locator = (
        episode(series, 1, 1),
        EpisodeRecord(MediaItem(series, "s01e01-alt"), 1, 1),
    )
    with pytest.raises(ValueError, match="ambiguous episode locator"):
        TvModule("tv", (TvRecord(series, "Show", (), duplicate_locator),))

    with pytest.raises(ValueError, match="another target"):
        TvModule(
            "tv",
            (
                TvRecord(
                    series,
                    "Show",
                    (),
                    (EpisodeRecord(item("movie", "movie", "wrong"), 1, 1),),
                ),
            ),
        )


def test_tv_rejects_partial_and_conflicting_numbering_resolution() -> None:
    series = target("tv", "show")
    first = episode(series, 1, 1, absolute=(10,))
    second = episode(series, 1, 2, absolute=(11,))
    module = TvModule("tv", (TvRecord(series, "Show", (), (first, second)),))
    evaluation = TargetEvaluation(series, TargetProvenance.SCOPED)
    base = ParsedRelease("x", "Show", "Show", "show")
    partial = DEFAULT_VIDEO_READER.wrap(
        replace(base, episodes=Episodes(seasons=(1,), numbers=(1, 3)))
    )
    conflict = DEFAULT_VIDEO_READER.wrap(
        replace(
            base,
            episodes=Episodes(seasons=(1,), numbers=(1,), absolute_numbers=(11,)),
        )
    )

    assert not module.claims(evaluation, (partial,))
    assert not module.claims(evaluation, (conflict,))


def test_scoped_identity_does_not_override_a_conflicting_title() -> None:
    series = target("tv", "show")
    module = TvModule("tv", (TvRecord(series, "Show", (), (episode(series, 1, 1),)),))
    conflicting = DEFAULT_VIDEO_READER.wrap(
        ParsedRelease(
            "Other.S01E01",
            "Other",
            "Other",
            "other",
            episodes=Episodes(seasons=(1,), numbers=(1,)),
        )
    )

    claims = module.claims(
        TargetEvaluation(series, TargetProvenance.SCOPED),
        (conflicting,),
    )

    assert not claims


_PRIMAL = target("tv", "item:v1:primal")
_ALIEN = target("movie", "alien")


def _primal_and_alien() -> ClaimCoordinator:
    """A library: the series a search grabbed the wrong show for, and a
    movie whose sequels share its first word."""

    series = TvRecord(
        _PRIMAL, "Primal", (), tuple(episode(_PRIMAL, 1, number) for number in (2, 3, 5))
    )
    return ClaimCoordinator(
        (
            TvModule("tv", (series,)),
            MovieModule("movie", (movie_record("alien", "Alien", 1979),)),
        )
    )


@pytest.mark.parametrize(
    ("name", "wanted"),
    [
        # Refused: a different title that merely starts with the target's.
        ("Primal Survivor S01E03 Killer Cold 1080p DSNP WEB-DL DD 5 1 H 264-Cinefeel", None),
        ("Primal Survivor S01E05 Killer Climb 1080p DSNP WEB-DL DD 5 1 H 264-Cinefeel", None),
        ("Alien Romulus 2024 1080p WEB-DL DDP5 1 H 264-GRP", None),
        ("Alien Romulus 1080p WEB-DL DDP5 1 H 264-GRP", None),
        ("Aliens 1986 1080p BluRay x264-GRP", None),
        # Accepted: the target's own title, with or without a year.
        ("Primal S01E03 Killer Cold 1080p DSNP WEB-DL DD 5 1 H 264-Cinefeel", ("s01e03",)),
        ("Primal.S01E02.River.of.Snakes.1080p.AMZN.WEB-DL.DDP5.1.H.264-NTb", ("s01e02",)),
        ("Primal (2019) S01E03 1080p WEB-DL-GRP", ("s01e03",)),
        ("Alien 1979 1080p BluRay x264-GRP", ("default",)),
    ],
)
def test_a_release_binds_a_title_only_by_its_whole_clean_title(
    name: str, wanted: tuple[str, ...] | None
) -> None:
    """Upstream binds by exact clean-title equality, never by prefix.

    The same claims answer a scoped search (automatic and interactive), an
    unscoped RSS resolve and a manual-import path, scoped or not.
    """

    coordinator = _primal_and_alien()
    owner = _PRIMAL if name.lower().startswith("primal") else _ALIEN
    views = {
        "search": coordinator.resolve(name, scope=(owner,)),
        "rss": coordinator.resolve(name),
        "import": coordinator.resolve_path(f"/downloads/{name}.mkv", scope=(owner,)),
        "import-discovery": coordinator.resolve_path(f"/downloads/{name}.mkv"),
    }
    for view, claims in views.items():
        claimed = {claim.items for claim in claims if claim.target == owner}
        if wanted is None:
            assert not claims, (view, claims)
        else:
            assert {tuple(item.key for item in items) for items in claimed} == {wanted}, view


_OFFICE_US = target("tv", "office-us")
_OFFICE_UK = target("tv", "office-uk")
_SHAMELESS_US = target("tv", "shameless-us")
_SHAMELESS_UK = target("tv", "shameless-uk")


def _same_titled_series(*, countries: bool = True) -> ClaimCoordinator:
    """Two pairs of series a provider such as TVmaze names alike, told apart
    only by the origin country the provider states."""

    def series(key: LibraryTarget, title: str, country: str) -> TvRecord:
        return TvRecord(
            key,
            title,
            (),
            (episode(key, 1, 1), episode(key, 5, 1)),
            original_country=country if countries else "",
        )

    return ClaimCoordinator(
        (
            TvModule(
                "tv",
                (
                    series(_OFFICE_US, "The Office", "US"),
                    series(_OFFICE_UK, "The Office", "GB"),
                    series(_SHAMELESS_US, "Shameless", "US"),
                    series(_SHAMELESS_UK, "Shameless", "GB"),
                ),
            ),
        )
    )


@pytest.mark.parametrize(
    ("name", "owner"),
    [
        ("The Office US S05E01 720p HDTV x264-GRP", _OFFICE_US),
        ("The.Office.US.S05E01.720p.HDTV.x264-GRP", _OFFICE_US),
        ("The Office (US) S05E01 720p HDTV x264-GRP", _OFFICE_US),
        ("Shameless.US.S01E01.720p.HDTV.x264-GRP", _SHAMELESS_US),
        ("The Office UK S01E01 720p HDTV x264-GRP", _OFFICE_UK),
        ("The.Office.UK.S01E01.720p.HDTV.x264-GRP", _OFFICE_UK),
        ("Shameless (UK) S01E01 720p HDTV x264-GRP", _SHAMELESS_UK),
    ],
)
def test_a_country_qualified_release_claims_only_the_series_from_that_country(
    name: str, owner: LibraryTarget
) -> None:
    """The origin country qualifies the title, as TVDB's `(US)` does
    upstream, so each release claims its own series and never the namesake.

    Without the country no series is singled out: a bare suffix is another
    title, and a bracketed one names only its part `The Office`,
    which both series hold.
    """

    coordinator = _same_titled_series()
    views = {
        "search": coordinator.resolve(name, scope=(owner,)),
        "rss": coordinator.resolve(name),
        "import-discovery": coordinator.resolve_path(f"/downloads/{name}.mkv"),
    }
    for view, claims in views.items():
        assert {claim.target for claim in claims} == {owner}, (view, claims)

    unknown = _same_titled_series(countries=False)
    for claims in (unknown.resolve(name), unknown.resolve_path(f"/downloads/{name}.mkv")):
        assert {claim.target for claim in claims} != {owner}, claims


def test_an_unqualified_release_still_names_every_same_titled_series() -> None:
    """The country adds a binding; it takes nothing from the plain title."""

    claims = _same_titled_series().resolve("The.Office.S01E01.720p.HDTV.x264-GRP")

    assert {claim.target for claim in claims} == {_OFFICE_US, _OFFICE_UK}


def test_a_derived_country_title_never_takes_a_match_from_a_real_title() -> None:
    """`Made` from India would derive `Made (IN)`, the key of the series
    `Made In`: the real title keeps it, in either order of the library."""

    made, made_in = target("tv", "made"), target("tv", "made-in")
    records = (
        TvRecord(made, "Made", (), (episode(made, 1, 1),), original_country="IN"),
        TvRecord(made_in, "Made In", (), (episode(made_in, 1, 1),)),
    )
    for ordered in (records, records[::-1]):
        coordinator = ClaimCoordinator((TvModule("tv", ordered),))
        for name in ("Made.In.S01E01.720p.HDTV.x264-GRP", "Made (IN) S01E01 720p HDTV x264-GRP"):
            claims = coordinator.resolve(name)
            assert {claim.target for claim in claims} == {made_in}, (name, claims)
        assert TvModule("tv", ordered).parser_context(made).aliases == ()


def test_country_qualified_titles_are_derived_only_where_they_add_a_binding() -> None:
    def context(record: TvRecord) -> TitleContext:
        return TvModule("tv", (record,)).parser_context(record.target)

    series = TvRecord(_OFFICE_US, "The Office", (), (episode(_OFFICE_US, 1, 1),))

    # No country stated: the context is exactly the held names.
    assert context(series).aliases == ()
    assert context(replace(series, original_country="US")).aliases == ("The Office (US)",)
    assert context(replace(series, original_country="GB")).aliases == ("The Office (UK)",)
    # A title already carrying the country, in either spelling, gains nothing.
    assert context(replace(series, title="The Office (US)", original_country="US")).aliases == ()
    assert context(replace(series, title="The Office UK", original_country="GB")).aliases == ()
    # A held alias already binding the qualified title stays the only one.
    held = replace(series, aliases=(TitleAlias("The Office US"),), original_country="US")
    assert context(held).aliases == ("The Office US",)
    # The derived title is a claim binding, never an indexer search term.
    module = TvModule("tv", (replace(series, original_country="US"),))
    queries = module.search_queries((MediaItem(_OFFICE_US, "s01e01"),))
    assert [query.query for query in queries] == ["The Office S01E01"]


def test_movie_year_and_external_id_mismatches_veto_claims() -> None:
    movie = target("movie", "identified")
    module = MovieModule(
        "movie",
        (
            MovieRecord(
                movie,
                "Identified",
                (),
                2024,
                (MovieEdition(MediaItem(movie, "default"), is_default=True),),
                tmdb_id=123,
                imdb_id="tt0000456",
            ),
        ),
    )
    evaluation = TargetEvaluation(movie, TargetProvenance.SCOPED)
    matching = ParsedRelease(
        "Identified.2024",
        "Identified",
        "Identified",
        "identified",
        year=2024,
        tmdb_id=123,
        imdb_id="456",
    )

    assert module.claims(evaluation, (DEFAULT_VIDEO_READER.wrap(matching),))
    assert not module.claims(evaluation, (DEFAULT_VIDEO_READER.wrap(replace(matching, year=2023)),))
    assert not module.claims(
        evaluation, (DEFAULT_VIDEO_READER.wrap(replace(matching, tmdb_id=999)),)
    )
    assert not module.claims(
        evaluation, (DEFAULT_VIDEO_READER.wrap(replace(matching, imdb_id="999")),)
    )


def test_modules_reject_foreign_and_unknown_targets() -> None:
    movie = target("movie", "known")
    module = MovieModule("movie", (movie_record("known", "Known", 2024),))

    with pytest.raises(ValueError, match="another module"):
        module.expand(target("tv", "known"))
    with pytest.raises(LookupError, match="this title is not in the library"):
        module.parser_context(target("movie", "missing"))
    assert module.expand(movie)


def test_coordinator_rejects_duplicate_module_owners() -> None:
    module = MovieModule("movie", ())
    with pytest.raises(ValueError, match="duplicate module owner"):
        ClaimCoordinator((module, module))


@pytest.mark.parametrize(
    ("violation", "message"),
    (
        ("duplicate-target", "duplicate targets"),
        ("foreign-target", "foreign target"),
        ("claim-target", "another target"),
        ("interpretation", "outside the target-local"),
        ("empty-items", "non-empty"),
        ("duplicate-items", "distinct"),
        ("foreign-item", "another target"),
        ("outside-expansion", "outside the target expansion"),
        ("two-claims", "multiple claims"),
    ),
)
def test_coordinator_rejects_invalid_module_output(violation: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ClaimCoordinator((BrokenModule(violation),)).resolve("Release.2024.1080p.WEB-DL")


def test_a_presentation_holds_the_same_items_the_module_expands() -> None:
    """The invariant the read surfaces count against.

    ``missing_count`` is derived from a target's presentation — an item with no
    file is one the host still wants — while the acquisition loop sweeps
    ``expand``. A module whose two answers disagreed would make the library
    list and the upgrade loop describe the same target differently.
    """

    show = target("tv", "show-name")
    modules = (
        MovieModule("movie", (movie_record("movie-title", "Movie Title", 2019),)),
        TvModule(
            "tv",
            (TvRecord(show, "Show Name", (), (episode(show, 1, 1), episode(show, 1, 2))),),
        ),
    )

    for module in modules:
        for presentation in module.presentations():
            presented = [item.item.key for item in presentation.items]
            assert presented == [item.key for item in module.expand(presentation.target)]
            assert presented


def test_discovery_looks_bindings_up_instead_of_testing_every_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Naming the targets a release binds does not walk the library.

    Each feed release was tested against every target, reparsing its title
    keys once per target: ~8 ms per release on a 574-title library. Counting
    title normalizations keeps the claim exact: a hundred times the unrelated
    titles must cost the same. The answer is unchanged, including a binding
    found only inside the raw value ("alien" in "aliens") and library order.
    """

    calls = calls_of(monkeypatch, normalize_title)
    releases = {
        "Aliens.1986.1080p.BluRay.x264-GRP": ("alien", "aliens"),
        "Alien.1979.1080p.BluRay.x264-GRP": ("alien",),
        "Blade.Runner.1982.Final.Cut.1080p.BluRay.x264-GRP": ("blade-runner",),
        "Unknown.Film.2001.1080p.BluRay.x264-GRP": (),
    }

    def discover(fillers: int) -> tuple[dict[str, tuple[str, ...]], int]:
        module = MovieModule(
            "movie",
            (
                movie_record("alien", "Alien", 1979),
                *(
                    movie_record(f"filler-{index}", f"Filler Picture {index:03d}", 2000)
                    for index in range(fillers)
                ),
                movie_record("aliens", "Aliens", 1986),
                movie_record("blade-runner", "Blade Runner", 1982, aliases=("Final Cut",)),
            ),
        )
        calls.clear()
        named = {
            release: tuple(
                found.key
                for found in module.possible_targets(
                    release, DEFAULT_VIDEO_READER.parse_candidates(release)
                )
            )
            for release in releases
        }
        return named, len(calls)

    small, small_calls = discover(3)
    large, large_calls = discover(300)

    assert small == large == releases
    # Above zero: the count reaches the lookups it is comparing.
    assert 0 < large_calls == small_calls


def test_the_binding_index_names_what_testing_each_target_names() -> None:
    """The index names what testing each target by hand would name.

    The expected targets are written out, so a fault in the index cannot agree
    with itself. A library must also answer as its targets do alone, in library
    order, which is what indexing them together could break. The fixture mixes
    owners, plain and season-scoped aliases, mixed-script and digit-heavy titles,
    and titles that are prefixes of one another.
    """

    def series(key: str, title: str, *aliases: TitleAlias) -> TvRecord:
        show = target("tv", key)
        return TvRecord(show, title, aliases, (episode(show, 1, 1, absolute=(1,)),))

    shows = (
        series("aot", "Attack on Titan", TitleAlias("進撃の巨人")),
        series(
            "jojo",
            "JoJo's Bizarre Adventure",
            TitleAlias("Diamond is Unbreakable", season=4),
        ),
        series("clover", "Black Clover"),
        series("clover-2", "Black Clover 2nd Season"),
        series("911", "9-1-1", TitleAlias("Nine One One")),
        series("24", "24"),
        series("1883", "1883"),
        series("the-100", "The 100"),
        series("show", "Show"),
        series("show-2", "Show 2"),
        series("gundam", "機動戦士ガンダム SEED"),
        series("title-a", "Title A"),
    )
    films = (
        movie_record("alien", "Alien", 1979),
        movie_record("aliens", "Aliens", 1986),
        movie_record("2001", "2001: A Space Odyssey", 1968),
        movie_record("blade-runner", "Blade Runner", 1982, aliases=("Final Cut",)),
        movie_record("seed", "SEED", 2001),
    )
    libraries: tuple[tuple[TvModule | MovieModule, tuple[TvModule | MovieModule, ...]], ...] = (
        (TvModule("tv", shows), tuple(TvModule("tv", (show,)) for show in shows)),
        (MovieModule("movie", films), tuple(MovieModule("movie", (film,)) for film in films)),
    )
    # Candidates, narrowed later: a title's prefix is named too ("Show" for "Show 2").
    pinned: dict[str, tuple[str, ...]] = {
        "Attack.on.Titan.S01E01.1080p.WEB-DL.x264-GRP": ("aot",),
        "[Group] 進撃の巨人 Attack on Titan - 01 [1080p].mkv": ("aot",),
        "[Group] Diamond is Unbreakable - 01 [720p].mkv": ("jojo",),
        "[Group] Black Clover 2nd Season - 02 [1080p].mkv": ("clover", "clover-2"),
        "Black.Clover.S02E02.1080p.WEB-DL.x264-GRP": ("clover",),
        "9-1-1.S01E01.1080p.WEB-DL.x264-GRP": ("911",),
        "Nine.One.One.S01E01.720p-GRP": ("911",),
        "24.S01E01.1080p.BluRay.x264-GRP": ("24",),
        "1883.S01E01.1080p.WEB-DL.x264-GRP": ("1883",),
        "The.100.S01E01.1080p.WEB-DL.x264-GRP": ("the-100",),
        "Show.2.S01E01.1080p.WEB-DL.x264-GRP": ("show", "show-2"),
        "Show.S01E01.1080p.WEB-DL.x264-GRP": ("show",),
        # Both libraries: the film's whole title is inside the raw value.
        "[Group] 機動戦士ガンダム SEED - 01 [720p].mkv": ("gundam", "seed"),
        # Named only by a neutral reading: the raw key drops the lone "A".
        "[Group] Title A / Title B - 01 [1080p].mkv": ("title-a",),
        # Named only inside the raw value, by the longest binding.
        "Best.of.JoJos.Bizarre.Adventure.S01E01.1080p.WEB-DL.x264-GRP": ("jojo",),
        "Aliens.1986.1080p.BluRay.x264-GRP": ("alien", "aliens"),
        "2001.A.Space.Odyssey.1968.1080p.BluRay.x264-GRP": ("2001",),
        "Blade.Runner.1982.Final.Cut.1080p.BluRay.x264-GRP": ("blade-runner",),
        "Unknown.Film.2001.1080p.BluRay.x264-GRP": (),
    }

    for release, targets in pinned.items():
        neutral = DEFAULT_VIDEO_READER.parse_candidates(release)
        answered: list[str] = []
        for library, alone in libraries:
            named = library.possible_targets(release, neutral)
            assert named == tuple(
                target for single in alone for target in single.possible_targets(release, neutral)
            ), release
            answered += [target.key for target in named]
        assert tuple(answered) == targets, release
