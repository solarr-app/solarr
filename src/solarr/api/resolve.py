"""Which library item a release name or file path is."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter
from pydantic import BaseModel, Field

from solarr.api.kernel import (
    MAX_NAME_LENGTH,
    LibraryRead,
    Runtime,
    RuntimeDep,
    parse_target,
)
from solarr.api.shared import RevisionResponse
from solarr.media import (
    ClaimCoordinator,
    LibraryTarget,
    MediaClaim,
    ReleaseReading,
    TargetPresentation,
)
from solarr_parser import (
    Detection,
    Modifier,
    ParsedRelease,
    Resolution,
    Source,
    normalize_title,
    parse_candidates,
    parse_path_candidates,
)


class ResolveBody(BaseModel):
    input: str = Field(max_length=MAX_NAME_LENGTH)
    targets: list[str] = Field(default_factory=list)


def build_router() -> APIRouter:
    router = APIRouter(dependencies=[LibraryRead])

    def resolve(body: ResolveBody, host: Runtime, *, path: bool) -> dict[str, object]:
        scope = [parse_target(specification) for specification in body.targets]
        modules = host.media_types.modules()
        coordinator = ClaimCoordinator(modules)
        by_owner = {module.owner: module for module in modules}

        def presentation(target: LibraryTarget) -> TargetPresentation:
            return by_owner[target.owner].presentation(target)

        if path:
            return resolution_payload(
                body.input,
                parse_path_candidates(body.input),
                coordinator.resolve_path(body.input, scope=tuple(scope)),
                mode="path",
                presentation=presentation,
            )
        return resolution_payload(
            body.input,
            parse_candidates(body.input),
            coordinator.resolve(body.input, scope=tuple(scope)),
            mode="name",
            presentation=presentation,
        )

    # Two operations rather than one with a flag, and named for what each
    # reads: a generated client reads ``resolveName`` and ``resolvePath`` as
    # the separate calls they are, which is the same reasoning
    # :func:`_register_instance_routes` applies to its own naming.
    @router.post(
        "/api/v1/resolve",
        operation_id="resolveName",
        response_model=ResolutionResponse,
    )
    def resolve_name(body: ResolveBody, host: RuntimeDep) -> dict[str, object]:
        """Read one release name: how it parses, and what it could belong to."""

        return resolve(body, host, path=False)

    @router.post(
        "/api/v1/resolve-path",
        operation_id="resolvePath",
        response_model=ResolutionResponse,
    )
    def resolve_path(body: ResolveBody, host: RuntimeDep) -> dict[str, object]:
        """The same reading, for a path rather than a bare release name."""

        return resolve(body, host, path=True)

    return router


class ParsedQualityResponse(BaseModel):
    """One release's quality as the parser read it, with how it read it.

    ``source_detection`` and ``resolution_detection`` say where each half came
    from — the name itself, or a fallback the parser applied. A person asking
    why a release was graded the way it was is asking that question, and a
    document that carried only the verdict could not answer it.
    """

    source: str
    #: The vertical line count as a number, so a client sorts rather than
    #: parses: ``1080``, not ``"1080p"``.
    resolution: int
    modifier: str
    revision: RevisionResponse
    source_detection: str
    resolution_detection: str


class ParsedEpisodesResponse(BaseModel):
    """The TV numbering a release name states, or nothing where it states none.

    The whole document is null on its parent when the name carries no TV
    structure at all, which is what makes a movie name distinguishable from a
    season pack whose numbers the parser failed to find. Inside it, an empty
    list means the name did not state that kind of number — the parser's own
    "not stated", not a zero.
    """

    seasons: list[int]
    numbers: list[int]
    absolute_numbers: list[int]
    #: Decimal special and recap numbers, which coexist with standard ones.
    special_absolute_numbers: list[float]
    air_date: str | None
    is_full_season: bool
    #: ``S02 Part 1`` answers 1; 0 means the release is not a partial pack.
    season_part: int
    #: ``2015.09.07.Part2`` answers 2; 0 means the episode is not multi-part.
    daily_part: int
    is_special: bool
    is_season_extra: bool
    is_split_episode: bool
    is_mini_series: bool
    #: The name states a whole season only by that season's own title, with no
    #: season number; always with ``is_full_season`` and empty ``seasons``. A
    #: claim answers the season the series' season-scoped alias binds.
    is_season_title: bool


class InterpretationResponse(BaseModel):
    """One way of reading a release name, stated in full.

    A name can be read more than one way — ``One Piece - 1174`` is an absolute
    number and also an S11E74 — so the host answers with readings rather than
    with a reading. Every field here is what this particular reading claims,
    not a merged best guess across all of them.
    """

    release_title: str
    title: str
    title_without_year: str
    normalized_title: str
    all_titles: list[str]
    year: int | None
    quality: ParsedQualityResponse
    languages: list[str]
    release_group: str | None
    release_hash: str | None
    edition: str | None
    #: Null where the name carries no TV structure at all.
    episodes: ParsedEpisodesResponse | None
    tmdb_id: int | None
    imdb_id: str | None
    #: The tag itself (``KORSUB``), not a flag, and null where there is none.
    hardcoded_subs: str | None
    #: Subtitle languages the name states; ``unknown`` is subtitles named
    #: without a language (``MultiSub``). Empty where it names none.
    subtitle_languages: list[str]


class ResolvedClaimResponse(BaseModel):
    """One target a release could belong to, and the reading that says so.

    The interpretation travels with the claim rather than beside it: two
    targets can claim one name under two different readings, and a client
    showing the claims without them would be showing a conclusion with its
    reasoning removed.
    """

    target: str
    #: The claimed target and items as their module names them.
    title: str
    items: list[str]
    item_labels: list[str]
    interpretation: InterpretationResponse


class ResolutionResponse(BaseModel):
    """What the host makes of one name: how it reads, and what it could be.

    Two answers in one document, because they answer different questions.
    ``neutral_interpretations`` is the parser alone, knowing nothing about this
    library — the readings of the name itself. ``claims`` is what the library's
    media modules did with those readings, and an empty list there beside a
    full list of interpretations is the informative case: the name parsed fine
    and nothing here matches it.

    ``mode`` echoes whether the input was read as a release name or as a path,
    so an answer is self-describing once it is away from the request.
    """

    input: str
    mode: str
    neutral_interpretations: list[InterpretationResponse]
    claims: list[ResolvedClaimResponse]


def interpretation_payload(release: ParsedRelease) -> dict[str, object]:
    episodes: dict[str, object] | None = None
    if release.episodes is not None:
        episodes = {
            "seasons": list(release.episodes.seasons),
            "numbers": list(release.episodes.numbers),
            "absolute_numbers": list(release.episodes.absolute_numbers),
            "special_absolute_numbers": list(release.episodes.special_absolute_numbers),
            "air_date": (
                release.episodes.air_date.isoformat()
                if release.episodes.air_date is not None
                else None
            ),
            "is_full_season": release.episodes.is_full_season,
            "season_part": release.episodes.season_part,
            "daily_part": release.episodes.daily_part,
            "is_special": release.episodes.is_special,
            "is_season_extra": release.episodes.is_season_extra,
            "is_split_episode": release.episodes.is_split_episode,
            "is_mini_series": release.episodes.is_mini_series,
            "is_season_title": release.episodes.is_season_title,
        }
    return {
        "release_title": release.release_title,
        "title": release.title,
        "title_without_year": release.title_without_year,
        "normalized_title": release.normalized_title,
        "all_titles": list(release.all_titles),
        "year": release.year,
        "quality": {
            "source": release.quality.source.value,
            "resolution": int(release.quality.resolution),
            "modifier": release.quality.modifier.value,
            "revision": {
                "version": release.quality.revision.version,
                "real": release.quality.revision.real,
                "is_repack": release.quality.revision.is_repack,
            },
            "source_detection": release.quality.source_detection.value,
            "resolution_detection": release.quality.resolution_detection.value,
        },
        "languages": [language.value for language in release.languages],
        "release_group": release.release_group,
        "release_hash": release.release_hash,
        "edition": release.edition,
        "episodes": episodes,
        "tmdb_id": release.tmdb_id,
        "imdb_id": release.imdb_id,
        "hardcoded_subs": release.hardcoded_subs,
        "subtitle_languages": [language.value for language in release.subtitle_languages],
    }


def _reading_interpretation_payload(
    reading: ReleaseReading, shown: TargetPresentation
) -> dict[str, object]:
    """Project a non-video ``ReleaseReading`` into the wire interpretation shape."""

    if isinstance(reading.detail, ParsedRelease):
        return interpretation_payload(reading.detail)
    return {
        "release_title": reading.release_title,
        "title": shown.title,
        "title_without_year": shown.title,
        "normalized_title": normalize_title(shown.title),
        "all_titles": [shown.title],
        "year": shown.year,
        "quality": {
            "source": Source.UNKNOWN.value,
            "resolution": int(Resolution.UNKNOWN),
            "modifier": Modifier.NONE.value,
            "revision": {
                "version": reading.revision.version,
                "real": reading.revision.real,
                "is_repack": reading.revision.is_repack,
            },
            "source_detection": Detection.UNKNOWN.value,
            "resolution_detection": Detection.UNKNOWN.value,
        },
        "languages": [language.value for language in reading.languages],
        "release_group": reading.release_group,
        "release_hash": None,
        "edition": reading.edition,
        "episodes": None,
        "tmdb_id": None,
        "imdb_id": None,
        "hardcoded_subs": None,
        "subtitle_languages": [],
    }


def resolution_payload(
    release_value: str,
    neutral: tuple[ParsedRelease, ...],
    claims: frozenset[MediaClaim],
    *,
    mode: str,
    presentation: Callable[[LibraryTarget], TargetPresentation],
) -> dict[str, object]:
    """The resolution, each claim named by its module's title and item labels.

    Keys stay beside the names: this answers which stored target a download
    matched, and the key is what the rest of the host records. The names are
    what a person reads first.
    """

    def named(claim: MediaClaim) -> dict[str, object]:
        shown = presentation(claim.target)
        labels = {item.item.key: item.label for item in shown.items}
        return {
            "target": f"{claim.target.owner}/{claim.target.key}",
            "title": shown.title,
            "items": [item.key for item in claim.items],
            "item_labels": [labels.get(item.key, item.key) for item in claim.items],
            "interpretation": _reading_interpretation_payload(claim.reading, shown),
        }

    def claim_order(claim: MediaClaim) -> tuple[str, str, tuple[str, ...], str]:
        return (
            claim.target.owner,
            claim.target.key,
            tuple(item.key for item in claim.items),
            claim.reading.release_title,
        )

    return {
        "input": release_value,
        "mode": mode,
        "neutral_interpretations": [interpretation_payload(item) for item in neutral],
        "claims": [named(claim) for claim in sorted(claims, key=claim_order)],
    }
