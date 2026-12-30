"""Quality definitions, profiles, the decision gates, and their persistence."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from pathlib import Path
from typing import override

import pytest

from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.policy.decision import DecisionPolicy, ReleaseGrade
from solarr.policy.formats import ReleaseContext
from solarr.policy.profiles import QualityProfileService
from solarr.quality.definitions import (
    DEFAULT_DEFINITIONS,
    DEFAULT_PROFILE,
    QualityDefinition,
    QualityGroup,
    QualityProfile,
    QualityRegistry,
)
from solarr.queue import RejectionCategory
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.quality import QualityProfileStore
from solarr_parser import (
    Language,
    ParsedRelease,
    Quality,
    Resolution,
    Revision,
    Source,
    parse,
)


def _parsed(release_title: str) -> ParsedRelease:
    parsed = parse(release_title)
    assert parsed is not None
    return parsed


def _profiles(tmp_path: Path) -> QualityProfileService:
    database = tmp_path / "library.db"
    migrate(database)
    return QualityProfileService(
        QualityRegistry(), QualityProfileStore(create_library_engine(database)), WriteCoordinator()
    )


def test_every_default_definition_is_matched_by_its_own_combinations() -> None:
    registry = QualityRegistry()

    for definition in DEFAULT_DEFINITIONS:
        for source, resolution, modifier in definition.combinations:
            matched = registry.match(Quality(source, resolution, modifier))
            assert matched is not None
            assert matched.id == definition.id


def test_definitions_are_ranked_by_registry_position_not_by_parser_enums() -> None:
    registry = QualityRegistry()

    assert registry.rank("sdtv") < registry.rank("hdtv-720p") < registry.rank("bluray-2160p")
    # WEBRip parses as a distinct source but ranks between WEBDL and Bluray at
    # the same resolution, which enum order would not give.
    assert registry.rank("webdl-1080p") < registry.rank("webrip-1080p")
    assert registry.rank("webrip-1080p") < registry.rank("bluray-1080p")


def test_a_registry_refuses_two_definitions_claiming_one_combination() -> None:
    duplicate = QualityDefinition(
        "webdl-1080p-again", "WEBDL again", Source.WEBDL, (Resolution.R1080,)
    )

    with pytest.raises(ValueError, match="both claim"):
        QualityRegistry((*DEFAULT_DEFINITIONS, duplicate))


def test_a_registry_refuses_a_repeated_definition_id() -> None:
    with pytest.raises(ValueError, match="duplicate quality definition id"):
        QualityRegistry((*DEFAULT_DEFINITIONS, DEFAULT_DEFINITIONS[0]))


def test_a_group_ranks_its_members_equally_and_omissions_are_disallowed() -> None:
    profile = QualityProfile(
        None,
        "web",
        "Web",
        (QualityGroup(("webdl-720p", "webrip-720p")), QualityGroup(("webdl-1080p",))),
    )

    assert profile.rank("webdl-720p") == profile.rank("webrip-720p") == 0
    assert profile.rank("webdl-1080p") == 1
    assert profile.rank("bluray-1080p") is None
    assert profile.definition_ids == {"webdl-720p", "webrip-720p", "webdl-1080p"}


def test_a_profile_refuses_to_rank_one_definition_twice() -> None:
    with pytest.raises(ValueError, match="more than once"):
        QualityProfile(
            None,
            "broken",
            "Broken",
            (QualityGroup(("webdl-1080p",)), QualityGroup(("webdl-1080p",))),
        )


def test_the_default_profile_allows_broadcast_web_and_disc_but_no_leaks() -> None:
    allowed = DEFAULT_PROFILE.definition_ids

    assert {"sdtv", "hdtv-1080p", "webdl-2160p", "bluray-2160p-remux"} <= allowed
    assert not allowed & {"cam", "telesync", "workprint", "raw-hd", "br-disk", "unknown"}


def test_the_policy_rejects_a_quality_no_definition_claims() -> None:
    registry = QualityRegistry((QualityDefinition("only", "Only", Source.TV, (Resolution.R720,)),))
    policy = DecisionPolicy(registry, QualityProfile(None, "k", "K", (QualityGroup(("only",)),)))
    unmatched = Quality(Source.BLURAY, Resolution.R1080)

    assessment = policy.assess(ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay.x264-GRP")))

    assert registry.match(unmatched) is None
    assert not assessment.accepted
    assert assessment.reason == "quality bluray/1080/none matches no quality definition"
    assert assessment.category is RejectionCategory.QUALITY


def test_a_profile_language_requirement_rejects_a_release_without_it() -> None:
    profile = QualityProfile(
        None, "fr", "French", (QualityGroup(("bluray-1080p",)),), Language.FRENCH
    )
    policy = DecisionPolicy(QualityRegistry(), profile)

    rejected = policy.assess(ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay.x264-GRP")))
    accepted = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.FRENCH.1080p.BluRay.x264-GRP"))
    )

    assert not rejected.accepted
    assert "requires language french" in rejected.reason
    assert rejected.category is RejectionCategory.LANGUAGE
    assert accepted.accepted
    assert accepted.category is None


def test_a_revision_tiebreaks_inside_one_definition_and_never_across_them() -> None:
    policy = DecisionPolicy(QualityRegistry(), DEFAULT_PROFILE)

    plain = policy.assess(ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay.x264-GRP")))
    repack = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.REPACK.1080p.BluRay.x264-GRP"))
    )
    worse_repack = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.REPACK.720p.HDTV.x264-GRP"))
    )

    assert plain.grade is not None
    assert repack.grade is not None
    assert worse_repack.grade is not None
    assert repack.grade.revision.version > plain.grade.revision.version
    assert repack.grade.ordering > plain.grade.ordering
    # A repack of a worse quality stays worse than the better quality.
    assert worse_repack.grade.ordering < plain.grade.ordering


def test_the_grade_ordering_puts_the_group_rank_ahead_of_every_revision_term() -> None:
    definition = QualityRegistry().get("bluray-1080p")
    better_group = ReleaseGrade(definition, 5, Revision())
    real_but_lower = ReleaseGrade(definition, 4, Revision(version=3, real=2, is_repack=True))

    assert better_group.ordering > real_but_lower.ordering


def test_assignment_survives_being_reassigned_and_is_keyed_on_the_target(tmp_path: Path) -> None:
    profiles = _profiles(tmp_path)
    movie = LibraryTarget("movie", "shared-key")
    series = LibraryTarget("tv", "shared-key")
    profiles.add(QualityProfile(None, "web", "Web", (QualityGroup(("webdl-1080p",)),)))
    profiles.add(QualityProfile(None, "disc", "Disc", (QualityGroup(("bluray-1080p",)),)))

    profiles.assign(movie, "web")
    profiles.assign(movie, "disc")
    profiles.assign(series, "web")

    assert profiles.assignment(movie) == "disc"
    # Two owners may use the same key for unrelated things; assignments do not
    # collide, and core still never reads what either owner means.
    assert profiles.assignment(series) == "web"


def _assigned_store(tmp_path: Path) -> QualityProfileStore:
    """Two assigned movies and a series sharing one movie's key; one movie unassigned."""

    database = tmp_path / "library.db"
    migrate(database)
    store = QualityProfileStore(create_library_engine(database))
    store.add(QualityProfile(None, "web", "Web", (QualityGroup(("webdl-1080p",)),)))
    store.add(QualityProfile(None, "disc", "Disc", (QualityGroup(("bluray-1080p",)),)))
    store.assign(LibraryTarget("movie", "alien"), "web")
    store.assign(LibraryTarget("movie", "heat"), "disc")
    store.assign(LibraryTarget("tv", "alien"), "disc")
    return store


def test_an_assignment_read_about_some_targets_reads_only_theirs(tmp_path: Path) -> None:
    # One title's page read every assignment in the library.
    store = _assigned_store(tmp_path)
    movie, series = LibraryTarget("movie", "alien"), LibraryTarget("tv", "alien")

    assert store.assignments([movie]) == {movie: "web"}
    # The same key under another owner is another target.
    assert store.assignments([series]) == {series: "disc"}
    assert store.assignments([LibraryTarget("movie", "unassigned")]) == {}
    assert store.assignments([]) == {}
    assert store.assignments() == {
        movie: "web",
        LibraryTarget("movie", "heat"): "disc",
        series: "disc",
    }


def test_an_assignment_read_past_the_keyed_limit_reads_every_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Past the limit one whole read is cheaper than reading by key; the
    # answer then holds more targets than asked, never fewer.
    monkeypatch.setattr("solarr.storage.quality.KEYED_READ_LIMIT", 1)
    store = _assigned_store(tmp_path)
    asked = [LibraryTarget("movie", "alien"), LibraryTarget("movie", "unassigned")]

    answer = store.assignments(asked)

    assert answer[LibraryTarget("movie", "alien")] == "web"
    assert LibraryTarget("movie", "unassigned") not in answer
    assert answer[LibraryTarget("tv", "alien")] == "disc"


def test_an_assignment_read_over_several_chunks_answers_every_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Targets are read in bounded IN lists; the chunks' answers are merged.
    monkeypatch.setattr("solarr.storage.generation._CHUNK", 1)
    store = _assigned_store(tmp_path)
    asked = [LibraryTarget("movie", "alien"), LibraryTarget("movie", "heat")]

    assert store.assignments(asked) == {asked[0]: "web", asked[1]: "disc"}


def test_effective_profiles_read_only_the_targets_asked_about(tmp_path: Path) -> None:
    _assigned_store(tmp_path)
    asked: list[Collection[LibraryTarget] | None] = []

    class Recording(QualityProfileStore):
        @override
        def assignments(
            self, targets: Collection[LibraryTarget] | None = None
        ) -> Mapping[LibraryTarget, str]:
            asked.append(targets)
            return super().assignments(targets)

    recording = Recording(create_library_engine(tmp_path / "library.db"))
    profiles = QualityProfileService(QualityRegistry(), recording, WriteCoordinator())
    movie, unassigned = LibraryTarget("movie", "alien"), LibraryTarget("movie", "unassigned")

    effective = profiles.effective_profiles((movie, unassigned))

    # Asked about exactly these targets, in whatever collection they come in.
    assert len(asked) == 1 and asked[0] is not None
    assert set(asked[0]) == {movie, unassigned}
    assert effective[movie].key == "web"
    # An unassigned target still uses the default profile.
    assert effective[unassigned] == DEFAULT_PROFILE
    policies = profiles.policies((movie,))
    assert set(policies) == {movie}
    assert policies[movie].profile.key == "web"


def test_a_stored_default_profile_overrides_the_built_in_one(tmp_path: Path) -> None:
    profiles = _profiles(tmp_path)
    profiles.add(
        QualityProfile(None, DEFAULT_PROFILE.key, "House rules", (QualityGroup(("sdtv",)),))
    )

    effective = profiles.effective(LibraryTarget("movie", "blade-runner"))

    assert effective.name == "House rules"
    assert effective.definition_ids == {"sdtv"}


class _DomainReader:
    """Minimal ReleaseReader stub carrying only a domain for service routing tests."""

    def __init__(self, domain: str) -> None:
        self._domain = domain

    @property
    def domain(self) -> str:
        return self._domain

    def parse_title(self, title: str) -> None:
        del title

    def parse_candidates(self, release_value: str) -> tuple[()]:
        del release_value
        return ()

    def parse_path_candidates(self, path: str) -> tuple[()]:
        del path
        return ()

    def fallback_candidates(self, release_value: str) -> tuple[()]:
        del release_value
        return ()

    def parse_with_context(self, release_value: str, context: object) -> tuple[()]:
        del release_value, context
        return ()

    def parse_path_with_context(self, path: str, context: object) -> tuple[()]:
        del path, context
        return ()

    def release_group(self, title: str) -> None:
        del title


def test_assign_refuses_profile_of_wrong_domain(tmp_path: Path) -> None:
    from solarr.library.service import BulkTargetEditService, LibraryDetailService
    from solarr.quality.definitions import VIDEO_DOMAIN, QualityCatalog
    from solarr.storage.details import ItemMonitoringStore, TargetDetailStore

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    writes = WriteCoordinator()
    try:
        video_registry = QualityRegistry()
        audio_defs = (
            QualityDefinition("unknown", "Unknown", domain="audiobook"),
            QualityDefinition("m4b-128", "M4B 128kbps", domain="audiobook"),
        )
        audio_registry = QualityRegistry(audio_defs, domain="audiobook")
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
        readers = {
            "movie": _DomainReader(VIDEO_DOMAIN),
            "tv": _DomainReader(VIDEO_DOMAIN),
            "audiobook": _DomainReader("audiobook"),
        }
        profiles = QualityProfileService(
            video_registry,
            QualityProfileStore(engine),
            writes,
            catalog=catalog,
            reader_for=lambda owner: readers[owner],
        )
        profiles.add(
            QualityProfile(
                None,
                "audio-hq",
                "Audio HQ",
                (QualityGroup(("m4b-128",)),),
                domain="audiobook",
            )
        )

        with pytest.raises(ValueError, match="domain"):
            profiles.assign(LibraryTarget("movie", "k1"), "audio-hq")

        details = LibraryDetailService(
            TargetDetailStore(engine), ItemMonitoringStore(engine), writes
        )
        bulk = BulkTargetEditService(details, profiles, lambda _t: True, writes)
        with pytest.raises(ValueError, match="domain"):
            bulk.apply((LibraryTarget("movie", "k1"),), profile="audio-hq")
    finally:
        engine.dispose()


def test_effective_uses_per_domain_default_profile(tmp_path: Path) -> None:
    from solarr.quality.definitions import VIDEO_DOMAIN, QualityCatalog

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        video_registry = QualityRegistry()
        audio_defs = (
            QualityDefinition("unknown", "Unknown", domain="audiobook"),
            QualityDefinition("m4b-128", "M4B 128kbps", domain="audiobook"),
        )
        audio_registry = QualityRegistry(audio_defs, domain="audiobook")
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
        readers = {
            "movie": _DomainReader(VIDEO_DOMAIN),
            "audiobook": _DomainReader("audiobook"),
        }
        profiles = QualityProfileService(
            video_registry,
            QualityProfileStore(engine),
            WriteCoordinator(),
            catalog=catalog,
            reader_for=lambda owner: readers[owner],
        )
        book = LibraryTarget("audiobook", "dune")
        movie = LibraryTarget("movie", "blade-runner")

        assert profiles.effective(book) == audio_default
        assert profiles.effective(movie) == DEFAULT_PROFILE
        assert profiles.effective_profiles((book, movie)) == {
            book: audio_default,
            movie: DEFAULT_PROFILE,
        }
    finally:
        engine.dispose()


def test_quality_catalog_default_exposes_video_and_audiobook_domains() -> None:
    from solarr.quality.definitions import (
        AUDIOBOOK_DEFINITIONS,
        AUDIOBOOK_DOMAIN,
        DEFAULT_AUDIOBOOK_PROFILE,
        DEFAULT_AUDIOBOOK_PROFILE_KEY,
        VIDEO_DOMAIN,
        QualityCatalog,
    )

    catalog = QualityCatalog.default()

    assert catalog.domains == (VIDEO_DOMAIN, AUDIOBOOK_DOMAIN)
    assert AUDIOBOOK_DOMAIN == "audiobook"
    assert DEFAULT_AUDIOBOOK_PROFILE_KEY == "default-audiobook"
    assert catalog.default_profile(VIDEO_DOMAIN) == DEFAULT_PROFILE
    assert catalog.default_profile(AUDIOBOOK_DOMAIN) == DEFAULT_AUDIOBOOK_PROFILE
    assert DEFAULT_AUDIOBOOK_PROFILE.key == DEFAULT_AUDIOBOOK_PROFILE_KEY
    assert DEFAULT_AUDIOBOOK_PROFILE.domain == AUDIOBOOK_DOMAIN

    audio_registry = catalog.registry(AUDIOBOOK_DOMAIN)
    assert audio_registry.definitions == AUDIOBOOK_DEFINITIONS
    assert [definition.id for definition in AUDIOBOOK_DEFINITIONS] == [
        "unknown",
        "mp3-low",
        "mp3-standard",
        "mp3-high",
        "aac-standard",
        "m4b-standard",
        "m4b-high",
        "flac",
    ]
    assert all(definition.domain == AUDIOBOOK_DOMAIN for definition in AUDIOBOOK_DEFINITIONS)


def test_default_audiobook_profile_ranks_unknown_lowest() -> None:
    from solarr.quality.definitions import AUDIOBOOK_DEFINITIONS, DEFAULT_AUDIOBOOK_PROFILE

    assert DEFAULT_AUDIOBOOK_PROFILE.rank("unknown") == 0
    assert DEFAULT_AUDIOBOOK_PROFILE.definition_ids == {
        definition.id for definition in AUDIOBOOK_DEFINITIONS
    }


def test_a_saved_audiobook_profile_is_left_as_it_was(tmp_path: Path) -> None:
    from solarr.quality.definitions import AUDIOBOOK_DOMAIN, DEFAULT_AUDIOBOOK_PROFILE

    database = tmp_path / "library.db"
    migrate(database)
    store = QualityProfileStore(create_library_engine(database))
    saved = QualityProfile(
        None,
        DEFAULT_AUDIOBOOK_PROFILE.key,
        "Mine",
        (QualityGroup(("m4b-high",)),),
        domain=AUDIOBOOK_DOMAIN,
    )
    store.add(saved)
    profiles = QualityProfileService(QualityRegistry(), store, WriteCoordinator())

    (stored,) = [item for item in profiles.list() if item.key == saved.key]

    assert stored.definition_ids == {"m4b-high"}


def test_grade_audio_facts_ranks_flac_m4b_aac_and_mp3_bitrates() -> None:
    from solarr.media.info import AudioTrack, MediaFacts
    from solarr.quality.definitions import (
        AUDIOBOOK_DEFINITIONS,
        AUDIOBOOK_DOMAIN,
        grade_audio_facts,
    )

    registry = QualityRegistry(AUDIOBOOK_DEFINITIONS, domain=AUDIOBOOK_DOMAIN)

    def facts(codec: str, bitrate: int) -> MediaFacts:
        return MediaFacts("mp4", 3600.0, None, (AudioTrack(codec, bitrate=bitrate),))

    mp3_low = grade_audio_facts(facts("mp3", 64_000), Path("book.mp3"))
    mp3_std = grade_audio_facts(facts("mp3", 128_000), Path("book.mp3"))
    mp3_high = grade_audio_facts(facts("mp3", 192_000), Path("book.mp3"))
    aac_std = grade_audio_facts(facts("aac", 96_000), Path("book.m4a"))
    m4b_std = grade_audio_facts(facts("aac", 64_000), Path("book.m4b"))
    m4b_high = grade_audio_facts(facts("aac", 128_000), Path("book.m4b"))
    flac = grade_audio_facts(facts("flac", 500_000), Path("book.flac"))

    assert (mp3_low, mp3_std, mp3_high, aac_std, m4b_std, m4b_high, flac) == (
        "mp3-low",
        "mp3-standard",
        "mp3-high",
        "aac-standard",
        "m4b-standard",
        "m4b-high",
        "flac",
    )
    assert (
        registry.rank(mp3_low)
        < registry.rank(mp3_std)
        < registry.rank(mp3_high)
        < registry.rank(aac_std)
        < registry.rank(m4b_std)
        < registry.rank(m4b_high)
        < registry.rank(flac)
    )
    # The codec decides; a name only tells a book file from another AAC.
    assert grade_audio_facts(facts("mp3", 64_000), Path("book.flac")) == "mp3-low"
    assert grade_audio_facts(facts("mp3", 64_000), Path("book.m4b")) == "mp3-low"
    assert grade_audio_facts(facts("aac", 128_000), Path("book.mp3")) == "aac-standard"
    assert grade_audio_facts(facts("aac", 128_000), Path("book.m4a")) == "aac-standard"
    assert grade_audio_facts(facts("aac", 128_000), Path("book.m4b")) == "m4b-high"
    # Missing probe falls back to container suffix, or unknown when unrecognized.
    assert grade_audio_facts(None, Path("book.flac")) == "flac"
    assert grade_audio_facts(None, Path("book.m4b")) == "m4b-standard"
    assert grade_audio_facts(None, Path("book.m4a")) == "aac-standard"
    assert grade_audio_facts(None, Path("book.opus")) == "aac-standard"
    assert grade_audio_facts(None, Path("book.ogg")) == "aac-standard"
    assert grade_audio_facts(None, Path("book.mp3")) == "mp3-standard"
    assert grade_audio_facts(None, Path("book.bin")) == "unknown"
