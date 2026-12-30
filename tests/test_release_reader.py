"""Tests for the opaque ReleaseReader seam across claims, decision, and formats."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

import solarr
from solarr.files.records import ItemFile
from solarr.media import (
    ClaimCoordinator,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    TargetEvaluation,
)
from solarr.media.reader import ReleaseReader, ReleaseReading, VideoReleaseReader
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import (
    CustomFormat,
    EditionSpecification,
    LanguageSpecification,
    QualityModifierSpecification,
    ReleaseContext,
    ReleaseGroupSpecification,
    ReleaseTitleSpecification,
    ResolutionSpecification,
    SourceSpecification,
    SubtitleLanguageSpecification,
)
from solarr.quality.definitions import (
    QualityDefinition,
    QualityGroup,
    QualityProfile,
    QualityRegistry,
)
from solarr_parser import (
    Language,
    Modifier,
    ParsedRelease,
    Resolution,
    Revision,
    Source,
    parse,
    parse_candidates,
)

from .conftest import calls_of


@dataclass(frozen=True, slots=True)
class _SyntheticBookDetail:
    author: str
    title: str
    codec: str


class _SyntheticAudiobookReader:
    """Minimal non-video ReleaseReader for testing opaque domain routing."""

    @property
    def domain(self) -> str:
        return "audiobook"

    def parse_title(self, title: str) -> ReleaseReading | None:
        if "[M4B 128kbps]" not in title:
            return None
        edition = "Unabridged" if "(Unabridged)" in title else None
        author, _, rest = title.partition(" - ")
        book_title = rest.split("(", 1)[0].split("[", 1)[0].strip() if rest else title
        return ReleaseReading(
            release_title=title,
            quality_definition_id="m4b-128",
            revision=Revision(),
            languages=(Language.ENGLISH,),
            release_group="AUDIOGRP",
            edition=edition,
            detail=_SyntheticBookDetail(author=author.strip(), title=book_title, codec="m4b"),
        )

    def parse_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        reading = self.parse_title(release_value)
        return () if reading is None else (reading,)

    def parse_path_candidates(self, path: str) -> tuple[ReleaseReading, ...]:
        return self.parse_candidates(Path(path).name)

    def fallback_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        del release_value
        return ()

    def parse_with_context(self, release_value: str, context: object) -> tuple[ReleaseReading, ...]:
        del context
        return self.parse_candidates(release_value)

    def parse_path_with_context(self, path: str, context: object) -> tuple[ReleaseReading, ...]:
        del context
        return self.parse_path_candidates(path)

    def release_group(self, title: str) -> str | None:
        reading = self.parse_title(title)
        return None if reading is None else reading.release_group


class _SyntheticAudiobookModule:
    """Minimal non-video MediaTypeModule backed by _SyntheticAudiobookReader."""

    def __init__(self, reader: ReleaseReader) -> None:
        self._reader = reader
        self.target = LibraryTarget("audiobook", "frank-herbert-dune")
        self.item = MediaItem(self.target, "book")

    @property
    def owner(self) -> str:
        return "audiobook"

    @property
    def reader(self) -> ReleaseReader:
        return self._reader

    def targets(self) -> tuple[LibraryTarget, ...]:
        return (self.target,)

    def possible_targets(
        self, release_value: str, neutral: tuple[ReleaseReading, ...]
    ) -> tuple[LibraryTarget, ...]:
        del release_value
        for reading in neutral:
            if isinstance(reading.detail, _SyntheticBookDetail) and reading.detail.title == "Dune":
                return (self.target,)
        return ()

    def parser_context(self, target: LibraryTarget) -> object:
        assert target == self.target
        return "Dune"

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
        assert target == self.target
        return (self.item,)

    def claims(
        self,
        evaluation: TargetEvaluation,
        interpretations: tuple[ReleaseReading, ...],
    ) -> frozenset[MediaClaim]:
        matched = [
            reading
            for reading in interpretations
            if isinstance(reading.detail, _SyntheticBookDetail) and reading.detail.title == "Dune"
        ]
        return frozenset(
            MediaClaim(evaluation.target, reading, (self.item,)) for reading in matched
        )

    def select(
        self, target: LibraryTarget, claims: frozenset[MediaClaim]
    ) -> tuple[MediaClaim, ...]:
        return tuple(claim for claim in claims if claim.target == target)


def test_video_release_reader_extracts_quality_id_revision_languages_and_group() -> None:
    reader = VideoReleaseReader(QualityRegistry())
    reading = reader.parse_title("Dune.2021.1080p.BluRay.PROPER.x264-GRP")

    assert reading is not None
    assert reader.domain == "video"
    assert reading.release_title == "Dune.2021.1080p.BluRay.PROPER.x264-GRP"
    assert reading.quality_definition_id == "bluray-1080p"
    assert reading.revision == Revision(2, 0, False)
    assert reading.release_group == "GRP"
    assert isinstance(reading.languages, tuple)
    assert all(isinstance(lang, Language) for lang in reading.languages)
    assert isinstance(reading.detail, ParsedRelease)


def test_claim_coordinator_routes_custom_non_video_reader_without_solarr_parser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = "Frank Herbert - Dune (Unabridged) [M4B 128kbps]"
    assert parse_candidates(release) == ()

    reader = _SyntheticAudiobookReader()
    module = _SyntheticAudiobookModule(reader)
    coordinator = ClaimCoordinator((module,))
    parser_calls = calls_of(monkeypatch, parse_candidates)

    claims = coordinator.resolve(release)

    assert parser_calls == []
    assert len(claims) == 1
    (claim,) = claims
    assert claim.target == module.target
    assert claim.items == (module.item,)
    assert claim.reading.quality_definition_id == "m4b-128"
    assert claim.reading.edition == "Unabridged"
    assert isinstance(claim.reading.detail, _SyntheticBookDetail)


def test_decision_policy_grades_and_rescores_via_injected_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio_registry = QualityRegistry(
        (QualityDefinition("m4b-128", "M4B 128kbps", Source.UNKNOWN, (Resolution.UNKNOWN,)),)
    )
    audio_profile = QualityProfile(
        None,
        "audiobook",
        "Audiobook",
        (QualityGroup(("m4b-128",)),),
        format_scores={"unabridged": 50},
    )
    unabridged = CustomFormat(
        None,
        "unabridged",
        "Unabridged",
        (ReleaseTitleSpecification(r"Unabridged"),),
    )
    audio_reader = _SyntheticAudiobookReader()
    audio_policy = DecisionPolicy(audio_registry, audio_profile, (unabridged,), reader=audio_reader)
    target = LibraryTarget("audiobook", "frank-herbert-dune")
    present = ItemFile(
        1,
        target,
        "book",
        "/audiobooks/Dune.m4b",
        "m4b-128",
        Revision(),
        123_456_789,
        0,
        "Frank Herbert - Dune (Unabridged) [M4B 128kbps]",
        None,
    )

    parse_calls = calls_of(monkeypatch, parse)

    grade = audio_policy.grade_present(present)
    assert grade is not None
    assert grade.definition.id == "m4b-128"
    assert grade.format_score == 50
    assert grade.matched_formats == ("unabridged",)
    assert parse_calls == []

    # Positive control: a video DecisionPolicy invokes solarr_parser.parse via VideoReleaseReader.
    video_registry = QualityRegistry()
    video_profile = QualityProfile(
        None,
        "video",
        "Video",
        (QualityGroup(("bluray-1080p",)),),
        format_scores={"x264": 10},
    )
    x264 = CustomFormat(None, "x264", "x264", (ReleaseTitleSpecification(r"x264"),))
    video_policy = DecisionPolicy(video_registry, video_profile, (x264,))
    video_score, _ = video_policy.title_score("Dune.2021.1080p.BluRay.x264-GRP", None)
    assert video_score == 10
    assert len(parse_calls) == 1


def test_video_only_specifications_return_false_for_non_video_readings() -> None:
    reader = _SyntheticAudiobookReader()
    reading = reader.parse_title("Frank Herbert - Dune (Unabridged) [M4B 128kbps]")
    assert reading is not None
    context = ReleaseContext(reading, size=100_000_000)

    assert ReleaseTitleSpecification(r"M4B").satisfied_by(context) is True
    assert ReleaseGroupSpecification(r"AUDIOGRP").satisfied_by(context) is True
    assert EditionSpecification(r"Unabridged").satisfied_by(context) is True
    assert LanguageSpecification(Language.ENGLISH).satisfied_by(context) is True

    assert SourceSpecification(Source.BLURAY).satisfied_by(context) is False
    assert ResolutionSpecification(Resolution.R1080).satisfied_by(context) is False
    assert QualityModifierSpecification(Modifier.REMUX).satisfied_by(context) is False
    assert SubtitleLanguageSpecification(Language.ENGLISH).satisfied_by(context) is False


def test_decision_and_coordinator_do_not_call_solarr_parser_parse_directly() -> None:
    app_root = Path(solarr.__file__).parent
    targets = (
        app_root / "policy" / "decision.py",
        app_root / "media" / "coordinator.py",
    )
    violations: list[str] = []
    for path in targets:
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "solarr_parser":
                for alias in node.names:
                    if alias.name.startswith("parse"):
                        violations.append(f"{path.name}:{node.lineno}: imports {alias.name}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "solarr_parser":
                        violations.append(f"{path.name}:{node.lineno}: imports solarr_parser")
    assert violations == []


def test_claim_coordinator_parses_once_per_shared_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from solarr.media import MovieModule, TvModule

    movies = MovieModule("movie", ())
    series = TvModule("tv", ())
    assert movies.reader is series.reader
    assert movies.reader.domain == "video"

    coordinator = ClaimCoordinator((movies, series))
    parser_calls = calls_of(monkeypatch, parse_candidates)

    coordinator.resolve("Dune.2021.1080p.BluRay.x264-GRP")

    assert len(parser_calls) == 1


def test_quality_profile_service_injects_owner_reader_into_policy_and_policies(
    tmp_path: Path,
) -> None:
    from solarr.host import WriteCoordinator
    from solarr.policy.profiles import QualityProfileService
    from solarr.quality.definitions import DEFAULT_PROFILE, VIDEO_DOMAIN, QualityCatalog
    from solarr.storage.database import create_library_engine, migrate
    from solarr.storage.quality import QualityProfileStore

    database = tmp_path / "profiles.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        video_registry = QualityRegistry()
        audio_registry = QualityRegistry(
            (
                QualityDefinition("unknown", "Unknown", domain="audiobook"),
                QualityDefinition("m4b-128", "M4B 128kbps", domain="audiobook"),
            ),
            domain="audiobook",
        )
        audio_default = QualityProfile(
            None,
            "audiobook-default",
            "Audiobook Any",
            (QualityGroup(("m4b-128",)),),
            domain="audiobook",
        )
        catalog = QualityCatalog(
            {
                VIDEO_DOMAIN: (video_registry, DEFAULT_PROFILE),
                "audiobook": (audio_registry, audio_default),
            }
        )
        audio_reader = _SyntheticAudiobookReader()
        video_reader = VideoReleaseReader(video_registry)
        readers: dict[str, ReleaseReader] = {
            "audiobook": audio_reader,
            "movie": video_reader,
        }
        service = QualityProfileService(
            video_registry,
            QualityProfileStore(engine),
            WriteCoordinator(),
            catalog=catalog,
            reader_for=lambda owner: readers[owner],
        )
        book_target = LibraryTarget("audiobook", "frank-herbert-dune")
        movie_target = LibraryTarget("movie", "dune-2021")

        assert service.policy(book_target).reader is audio_reader
        assert service.policy(movie_target).reader is video_reader

        resolved = service.policies((book_target, movie_target))
        assert resolved[book_target].reader is audio_reader
        assert resolved[movie_target].reader is video_reader
    finally:
        engine.dispose()


class _PermissiveNonVideoReader:
    """Second-domain reader that returns a neutral reading for any filename."""

    @property
    def domain(self) -> str:
        return "audiobook"

    def parse_title(self, title: str) -> ReleaseReading | None:
        return ReleaseReading(
            release_title=title,
            quality_definition_id="m4b-128",
            revision=Revision(),
            languages=(),
            release_group=None,
            edition=None,
            detail=_SyntheticBookDetail(author="Unknown", title=title, codec="m4b"),
        )

    def parse_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        reading = self.parse_title(release_value)
        return () if reading is None else (reading,)

    def parse_path_candidates(self, path: str) -> tuple[ReleaseReading, ...]:
        return self.parse_candidates(Path(path).name)

    def fallback_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        del release_value
        return ()

    def parse_with_context(self, release_value: str, context: object) -> tuple[ReleaseReading, ...]:
        del context
        return self.parse_candidates(release_value)

    def parse_path_with_context(self, path: str, context: object) -> tuple[ReleaseReading, ...]:
        del context
        return self.parse_path_candidates(path)

    def release_group(self, title: str) -> str | None:
        del title
        return None


def test_resolve_path_movie_match_not_hidden_by_permissive_other_domain_reader() -> None:
    from solarr.media import MovieEdition, MovieModule, MovieRecord

    target = LibraryTarget("movie", "dune-2021")
    edition = MovieEdition(MediaItem(target, "theatrical"), is_default=True)
    movies = MovieModule("movie", (MovieRecord(target, "Dune", (), 2021, (edition,)),))
    permissive = _SyntheticAudiobookModule(_PermissiveNonVideoReader())
    coordinator = ClaimCoordinator((movies, permissive))

    claims = coordinator.resolve_path("Dune.mkv")

    assert len(claims) == 1
    (claim,) = claims
    assert claim.target == target
