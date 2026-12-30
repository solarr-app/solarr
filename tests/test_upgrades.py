"""Item file state, the cutoff, and the upgrade loop's gate."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from solarr.acquisition.upgrades import ItemFileService
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.policy.decision import (
    DecisionPolicy,
    ReleaseAssessment,
    ReleaseGrade,
    feed_since,
    revision_key,
)
from solarr.policy.formats import CustomFormat, ReleaseContext, ReleaseTitleSpecification
from solarr.quality.definitions import QualityGroup, QualityProfile, QualityRegistry
from solarr.queue import RejectionCategory
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.files import ItemFileStore
from solarr_parser import ParsedRelease, Revision, parse

from .conftest import calls_of

TARGET = LibraryTarget("movie", "blade-runner")

_HEVC = CustomFormat(None, "hevc", "HEVC", (ReleaseTitleSpecification("x265"),))


def _parsed(release_title: str) -> ParsedRelease:
    parsed = parse(release_title)
    assert parsed is not None
    return parsed


def _files(tmp_path: Path) -> ItemFileService:
    database = tmp_path / "library.db"
    migrate(database)
    return ItemFileService(ItemFileStore(create_library_engine(database)), WriteCoordinator())


def _profile(
    *,
    cutoff: str | None = None,
    cutoff_format_score: int = 0,
    upgrade_allowed: bool = True,
    scores: dict[str, int] | None = None,
    min_upgrade_format_score: int = 1,
) -> QualityProfile:
    return QualityProfile(
        None,
        "web",
        "Web",
        (
            QualityGroup(("hdtv-720p",)),
            QualityGroup(("webdl-1080p",)),
            QualityGroup(("bluray-1080p",)),
        ),
        None,
        scores or {},
        -10_000,
        cutoff,
        cutoff_format_score,
        upgrade_allowed,
        min_upgrade_format_score,
    )


def _present(release_title: str, quality: str, *, score: int = 0) -> ItemFile:
    interpretation = _parsed(release_title)
    return ItemFile(
        None,
        TARGET,
        "default",
        f"/library/{release_title}.mkv",
        quality,
        interpretation.quality.revision,
        700,
        score,
        release_title,
    )


def test_a_profile_cutting_off_at_a_quality_it_does_not_rank_is_refused() -> None:
    with pytest.raises(ValueError, match="cuts off at 'bluray-2160p', which it does not rank"):
        _profile(cutoff="bluray-2160p")


def test_an_unset_cutoff_means_the_best_quality_the_profile_allows() -> None:
    policy = DecisionPolicy(QualityRegistry(), _profile())

    assert not policy.meets_cutoff(_present("Blade.Runner.1982.1080p.WEB-DL-GRP", "webdl-1080p"))
    assert policy.meets_cutoff(_present("Blade.Runner.1982.1080p.BluRay-GRP", "bluray-1080p"))


def test_a_named_cutoff_is_met_by_anything_at_or_above_it() -> None:
    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="webdl-1080p"))

    assert not policy.meets_cutoff(_present("Blade.Runner.1982.720p.HDTV-GRP", "hdtv-720p"))
    assert policy.meets_cutoff(_present("Blade.Runner.1982.1080p.WEB-DL-GRP", "webdl-1080p"))
    assert policy.meets_cutoff(_present("Blade.Runner.1982.1080p.BluRay-GRP", "bluray-1080p"))


def test_a_cutoff_score_is_a_second_condition_on_the_same_cutoff() -> None:
    policy = DecisionPolicy(
        QualityRegistry(),
        _profile(cutoff="webdl-1080p", cutoff_format_score=100, scores={"hevc": 100}),
        (_HEVC,),
    )

    plain = _present("Blade.Runner.1982.1080p.WEB-DL.x264-GRP", "webdl-1080p")
    scored = _present("Blade.Runner.1982.1080p.WEB-DL.x265-GRP", "webdl-1080p")

    # Quality alone is not enough once the profile also wants points.
    assert not policy.meets_cutoff(plain)
    assert policy.meets_cutoff(scored)


def test_the_present_file_is_regraded_from_its_retained_title_not_its_stored_score() -> None:
    present = _present("Blade.Runner.1982.1080p.WEB-DL.x265-GRP", "webdl-1080p", score=0)
    policy = DecisionPolicy(QualityRegistry(), _profile(scores={"hevc": 250}), (_HEVC,))

    assessment = policy.assess(ReleaseContext(_parsed(present.release_title), present.size))
    grade = policy.grade_present(present)

    assert assessment.accepted
    assert assessment.grade is not None
    assert assessment.grade.format_score == 250
    # The stored score is history; what the profile scores the file at now is
    # what decides whether a candidate improves on it.
    assert present.format_score == 0
    assert grade is not None
    assert grade.format_score == 250
    assert grade.matched_formats == ("hevc",)


def test_a_release_must_strictly_improve_on_the_present_file() -> None:
    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="bluray-1080p"))
    present = _present("Blade.Runner.1982.1080p.WEB-DL-GRP", "webdl-1080p")

    equal = policy.assess(ReleaseContext(_parsed("Blade.Runner.1982.1080p.WEB-DL-OTHER")), present)
    worse = policy.assess(ReleaseContext(_parsed("Blade.Runner.1982.720p.HDTV-GRP")), present)
    better = policy.assess(ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay-GRP")), present)

    assert not equal.accepted
    assert equal.reason == (
        "WEBDL-1080p scoring 0 does not improve on the present WEBDL-1080p scoring 0"
    )
    assert not worse.accepted
    assert better.accepted


def test_a_profile_can_require_an_upgrade_to_be_worth_the_download() -> None:
    """ADR-0028 Decision 7: the minimum increase gates points, not quality.

    A profile whose scores differ by less than its minimum is what stops the
    upgrade loop churning through releases that are barely better. It applies at
    equal quality rank only — a better quality is an upgrade whatever the formats
    say — which is the half a threshold on the whole assessment would get wrong.
    """

    present = _present("Blade.Runner.1982.1080p.WEB-DL.x264-GRP", "webdl-1080p")
    same_quality = ReleaseContext(_parsed("Blade.Runner.1982.1080p.WEB-DL.x265-GRP"))
    better_quality = ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay.x264-GRP"))

    demanding = DecisionPolicy(
        QualityRegistry(),
        _profile(scores={"hevc": 100}, min_upgrade_format_score=250),
        (_HEVC,),
    )
    refused = demanding.assess(same_quality, present)
    assert not refused.accepted
    assert refused.reason == (
        "WEBDL-1080p scoring 100 beats the present WEBDL-1080p scoring 0 by 100, "
        "below the 250 profile 'Web' requires"
    )
    assert demanding.assess(better_quality, present).accepted

    # The same release, against a profile that asks for no more than it offers.
    content = DecisionPolicy(
        QualityRegistry(),
        _profile(scores={"hevc": 100}, min_upgrade_format_score=100),
        (_HEVC,),
    )
    assert content.assess(same_quality, present).accepted


def test_a_repack_of_the_present_quality_is_an_improvement() -> None:
    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="bluray-1080p"))
    present = _present("Blade.Runner.1982.1080p.WEB-DL-GRP", "webdl-1080p")

    repack = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.REPACK.1080p.WEB-DL-GRP")), present
    )

    assert repack.accepted
    assert present.revision == Revision()


def test_a_profile_that_forbids_upgrades_refuses_even_a_better_release() -> None:
    policy = DecisionPolicy(QualityRegistry(), _profile(upgrade_allowed=False))
    present = _present("Blade.Runner.1982.720p.HDTV-GRP", "hdtv-720p")

    assessment = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay-GRP")), present
    )

    assert not assessment.accepted
    assert assessment.reason == (
        "profile 'Web' does not allow upgrading the present HDTV-720p file"
    )


def test_a_file_already_at_the_cutoff_stops_the_search() -> None:
    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="webdl-1080p"))
    present = _present("Blade.Runner.1982.1080p.WEB-DL-GRP", "webdl-1080p")

    assessment = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay-GRP")), present
    )

    assert not assessment.accepted
    assert assessment.reason == "the present WEBDL-1080p file already meets the 'Web' cutoff"
    assert assessment.category is RejectionCategory.NOT_UPGRADE


def test_a_present_file_the_profile_no_longer_allows_is_no_bar_at_all() -> None:
    policy = DecisionPolicy(QualityRegistry(), _profile())
    # The profile ranks no CAM, so the file on disk cannot be graded by it.
    present = _present("Blade.Runner.1982.CAM-GRP", "cam")

    assert policy.grade_present(present) is None
    assert not policy.meets_cutoff(present)
    assert policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.720p.HDTV-GRP")), present
    ).accepted
    assert policy.grade_present(_present("Blade.Runner.1982.1080p.WEB-DL-GRP", "hologram")) is None


def test_cutoff_unmet_is_quality_alone_and_the_first_allowed_quality_without_upgrades() -> None:
    """Upstream's ``EpisodeCutoffService``/``MovieCutoffService``."""

    registry = QualityRegistry()
    open_profile = DecisionPolicy(registry, _profile(cutoff="bluray-1080p"))
    locked = DecisionPolicy(registry, _profile(cutoff="bluray-1080p", upgrade_allowed=False))
    hdtv = _present("Blade.Runner.1982.720p.HDTV-GRP", "hdtv-720p")
    sdtv = _present("Blade.Runner.1982.HDTV-GRP", "sdtv")
    uhd = _present("Blade.Runner.1982.2160p.BluRay-GRP", "bluray-2160p")

    assert open_profile.cutoff_shortfall(hdtv) == "the present HDTV-720p file is below the cutoff"
    # Without upgrades the cutoff is the first allowed quality.
    assert locked.cutoff_shortfall(hdtv) is None
    # A disallowed quality is unmet only when it ranks below the cutoff.
    for policy in (open_profile, locked):
        assert policy.cutoff_shortfall(sdtv) == (
            "the present SDTV file is not allowed by the profile and ranks below the cutoff"
        )
        assert policy.cutoff_shortfall(uhd) is None


def test_a_format_score_shortfall_is_named_and_wanted_only_by_automatic_grabs() -> None:
    plain = _present("Blade.Runner.1982.1080p.WEB-DL.x264-GRP", "webdl-1080p")
    scored = DecisionPolicy(
        QualityRegistry(),
        _profile(cutoff="webdl-1080p", cutoff_format_score=100, scores={"hevc": 100}),
        (_HEVC,),
    )
    locked = DecisionPolicy(
        QualityRegistry(),
        _profile(
            cutoff="webdl-1080p",
            cutoff_format_score=100,
            scores={"hevc": 100},
            upgrade_allowed=False,
        ),
        (_HEVC,),
    )

    assert scored.cutoff_shortfall(plain) is None
    assert scored.cutoff_shortfall(plain, formats=True) == (
        "the present WEBDL-1080p file scores 0, below the 100 cutoff format score"
    )
    assert locked.cutoff_shortfall(plain, formats=True) is None


def test_a_profile_without_upgrades_never_replaces_a_present_file() -> None:
    """Upstream's ``UpgradeAllowedSpecification``, even for a file it does not allow."""

    policy = DecisionPolicy(QualityRegistry(), _profile(upgrade_allowed=False))
    present = _present("Blade.Runner.1982.HDTV-GRP", "sdtv")

    assessment = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay-GRP")), present
    )

    assert not assessment.accepted
    assert assessment.reason == ("profile 'Web' does not allow upgrading the present SDTV file")


def test_a_profile_without_upgrades_takes_a_proper_of_the_present_quality() -> None:
    """Upstream's ``IsUpgradeAllowed`` and ``CutoffNotMet`` both pass a
    revision upgrade (``IsRevisionUpgrade``): same quality, better revision."""

    policy = DecisionPolicy(QualityRegistry(), _profile(upgrade_allowed=False))
    present = _present("Blade.Runner.1982.1080p.WEB-DL-GRP", "webdl-1080p")

    proper = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.PROPER.1080p.WEB-DL-GRP")), present
    )
    other_quality = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.PROPER.1080p.BluRay-GRP")), present
    )
    same = policy.assess(ReleaseContext(_parsed("Blade.Runner.1982.1080p.WEB-DL-OTHER")), present)

    assert proper.accepted
    assert not other_quality.accepted
    assert not same.accepted
    assert same.reason == "profile 'Web' does not allow upgrading the present WEBDL-1080p file"


def test_a_proper_replaces_a_present_file_that_meets_the_cutoff() -> None:
    """``QualityCutoffNotMet`` is true for a revision upgrade."""

    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="webdl-1080p"))
    present = _present("Blade.Runner.1982.REPACK.1080p.WEB-DL-GRP", "webdl-1080p")

    # Upstream's ``Revision.CompareTo`` ranks a REAL above any version.
    real = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.REAL.1080p.WEB-DL-GRP")), present
    )
    repack = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.REPACK.1080p.WEB-DL-OTHER")), present
    )

    assert policy.meets_cutoff(present)
    assert real.accepted
    assert not repack.accepted
    assert repack.reason == "the present WEBDL-1080p file already meets the 'Web' cutoff"


def test_a_present_file_the_profile_does_not_list_is_compared_by_profile_order() -> None:
    """Upstream's profile keeps every quality in order, so a 2160p file
    in a 1080p profile meets the cutoff and is better than any 1080p release;
    the registry's order stands in for it."""

    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="bluray-1080p"))
    uhd = _present("Blade.Runner.1982.2160p.BluRay-GRP", "bluray-2160p")
    between = DecisionPolicy(
        QualityRegistry(),
        QualityProfile(
            None,
            "gap",
            "Gap",
            (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",))),
            cutoff="bluray-1080p",
        ),
    )
    webdl = _present("Blade.Runner.1982.1080p.WEB-DL-GRP", "webdl-1080p")

    downgrade = policy.assess(ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay-GRP")), uhd)
    lower = between.assess(ReleaseContext(_parsed("Blade.Runner.1982.720p.HDTV-GRP")), webdl)
    higher = between.assess(ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay-GRP")), webdl)

    assert not downgrade.accepted
    assert downgrade.reason == (
        "the present Bluray-2160p file is not allowed by the profile and does not rank "
        "below the 'Web' cutoff"
    )
    assert not lower.accepted
    assert lower.reason == (
        "HDTV-720p does not improve on the present WEBDL-1080p file, which the profile "
        "does not allow"
    )
    assert higher.accepted


def test_every_present_file_of_a_pack_is_a_bar() -> None:
    """A file the profile does not list is a bar among a pack's files too."""

    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="bluray-1080p"))
    present = (
        _present("Blade.Runner.1982.720p.HDTV-GRP", "hdtv-720p"),
        _present("Blade.Runner.1982.2160p.BluRay-GRP", "bluray-2160p"),
    )

    assessment = policy.assess(
        ReleaseContext(_parsed("Blade.Runner.1982.1080p.BluRay-GRP")), present
    )

    assert not assessment.accepted
    assert assessment.reason.startswith("the present Bluray-2160p file is not allowed")


def test_a_repack_is_taken_only_from_the_present_file_s_release_group() -> None:
    """Upstream's ``RepackSpecification`` (a PROPER may be any group's)."""

    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="webdl-1080p"))
    present = _present("Show.S05E03.1080p.WEB-DL-NTb", "webdl-1080p")
    unknown = _present("Show.S05E03.1080p.WEB-DL", "webdl-1080p")

    def refusal(title: str, file: ItemFile = present) -> str | None:
        assessment = policy.assess(ReleaseContext(_parsed(title)), file)
        return None if assessment.accepted else assessment.reason

    assert refusal("Show.S05E03.REPACK.1080p.WEB-DL-FLUX") == (
        "this repack is by FLUX, not NTb, who released the present file"
    )
    assert refusal("Show.S05E03.REPACK.1080p.WEB-DL-ntb") is None
    assert refusal("Show.S05E03.PROPER.1080p.WEB-DL-FLUX") is None
    assert refusal("Show.S05E03.REPACK.1080p.WEB-DL-NTb", unknown) == (
        "the present file's release group is unknown, so no repack can match it"
    )


def test_rss_sync_takes_a_proper_only_of_a_file_added_in_the_last_week() -> None:
    """Upstream's ``ProperSpecification``, RSS sync only; unknown is old."""

    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="webdl-1080p"))
    since = feed_since(datetime(2026, 10, 11, 15, tzinfo=UTC))
    proper = ReleaseContext(_parsed("Show.S05E03.PROPER.1080p.WEB-DL-NTb"))
    file = _present("Show.S05E03.1080p.WEB-DL-NTb", "webdl-1080p")
    stale = replace(file, added=since - timedelta(seconds=1))

    assert since == datetime(2026, 10, 4, tzinfo=UTC)
    assert policy.assess(proper, replace(file, added=since), feed_since=since).accepted
    assert policy.assess(proper, stale, feed_since=since).reason == (
        "the present file is too old for a proper or repack from RSS sync"
    )
    assert not policy.assess(proper, file, feed_since=since).accepted
    # A search is no feed: the file's age does not matter.
    assert policy.assess(proper, file).accepted


def test_a_revision_scoring_below_the_present_file_is_refused_as_import_would() -> None:
    """The import check refuses a lower score at the same quality, so the
    gate refuses it first rather than grab a release that cannot import."""

    policy = DecisionPolicy(
        QualityRegistry(), _profile(cutoff="webdl-1080p", scores={"hevc": 100}), (_HEVC,)
    )
    present = _present("Show.S05E03.1080p.WEB-DL.x265-NTb", "webdl-1080p")

    def assess(title: str) -> str:
        return policy.assess(ReleaseContext(_parsed(title)), present).reason

    assert assess("Show.S05E03.PROPER.1080p.WEB-DL.x264-NTb") == (
        "WEBDL-1080p scoring 0 is a revision of the present file but scores below its 100"
    )
    assert assess("Show.S05E03.PROPER.1080p.WEB-DL.x265-NTb").startswith("accepted")


def test_a_lower_revision_is_refused_before_any_score_is_compared() -> None:
    """Upstream's ``BetterRevision``, with one revision order: a REAL
    outranks a REPACK in the gate, the ranking and the import check."""

    policy = DecisionPolicy(
        QualityRegistry(), _profile(cutoff="bluray-1080p", scores={"hevc": 100}), (_HEVC,)
    )
    proper = _present("Show.S05E03.PROPER.1080p.WEB-DL.x264-NTb", "webdl-1080p")
    real = _present("Show.S05E03.REAL.1080p.WEB-DL.x264-NTb", "webdl-1080p")
    repack = _present("Show.S05E03.REPACK.1080p.WEB-DL.x264-NTb", "webdl-1080p")
    higher = "the present WEBDL-1080p file is a higher revision than this release"

    def assess(title: str, present: ItemFile) -> str:
        return policy.assess(ReleaseContext(_parsed(title)), present).reason

    assert assess("Show.S05E03.1080p.WEB-DL.x265-NTb", proper) == higher
    assert assess("Show.S05E03.REPACK.1080p.WEB-DL.x264-NTb", real) == higher
    assert assess("Show.S05E03.REAL.1080p.WEB-DL.x264-NTb", repack).startswith("accepted")
    assert revision_key(Revision(1, 1)) > revision_key(Revision(2, 0, is_repack=True))
    # The ranking among accepted releases agrees.
    webdl = QualityRegistry().get("webdl-1080p")
    real_grade = ReleaseGrade(webdl, 1, Revision(1, 1))
    assert real_grade.ordering > ReleaseGrade(webdl, 1, Revision(2, 0, is_repack=True)).ordering


def test_the_revision_is_compared_across_a_quality_group_before_the_score() -> None:
    """Upstream's ``IsUpgradable`` compares the revision of two qualities
    of one group before their scores: a lower revision is refused whatever it
    scores, a higher one is taken without the minimum increase, and one
    scoring below the present file is refused as import would refuse it."""

    profile = replace(
        _profile(cutoff="bluray-1080p", scores={"hevc": 100}, min_upgrade_format_score=500),
        groups=(
            QualityGroup(("hdtv-720p",)),
            QualityGroup(("webdl-1080p", "webrip-1080p")),
            QualityGroup(("bluray-1080p",)),
        ),
    )
    policy = DecisionPolicy(QualityRegistry(), profile, (_HEVC,))
    proper = _present("Show.S05E03.PROPER.1080p.WEB-DL.x264-NTb", "webdl-1080p")
    plain = _present("Show.S05E03.1080p.WEB-DL.x264-NTb", "webdl-1080p")
    scored = _present("Show.S05E03.1080p.WEB-DL.x265-NTb", "webdl-1080p")

    def assess(title: str, present: ItemFile) -> str:
        return policy.assess(ReleaseContext(_parsed(title)), present).reason

    assert assess("Show.S05E03.1080p.WEBRip.x265-NTb", proper) == (
        "the present WEBDL-1080p file is a higher revision than this release"
    )
    assert assess("Show.S05E03.PROPER.1080p.WEBRip.x265-NTb", plain).startswith("accepted")
    assert assess("Show.S05E03.PROPER.1080p.WEBRip.x264-NTb", scored) == (
        "WEBRip-1080p scoring 0 is a higher revision than the present WEBDL-1080p file "
        "but scores below its 100"
    )
    # An equal score is no bar: only a lower one is refused.
    assert assess("Show.S05E03.PROPER.1080p.WEBRip.x264-NTb", plain).startswith("accepted")
    # The cutoff and the upgrade setting still apply: only a revision of the
    # identical quality passes them.
    met = _present("Show.S05E03.1080p.WEB-DL.x265-NTb", "webdl-1080p")
    at_cutoff = DecisionPolicy(
        QualityRegistry(), replace(profile, cutoff="webdl-1080p", cutoff_format_score=100), (_HEVC,)
    )
    assert at_cutoff.assess(
        ReleaseContext(_parsed("Show.S05E03.PROPER.1080p.WEBRip.x265-NTb")), met
    ).reason == ("the present WEBDL-1080p file already meets the 'Web' cutoff")
    frozen = DecisionPolicy(QualityRegistry(), replace(profile, upgrade_allowed=False), (_HEVC,))
    assert frozen.assess(
        ReleaseContext(_parsed("Show.S05E03.PROPER.1080p.WEBRip.x265-NTb")), plain
    ).reason == ("profile 'Web' does not allow upgrading the present WEBDL-1080p file")
    webdl = QualityRegistry().get("webdl-1080p")
    assert (
        ReleaseGrade(webdl, 1, Revision(version=2)).ordering
        > ReleaseGrade(webdl, 1, Revision(), 100).ordering
    )


def test_a_file_shared_by_several_items_is_one_bar(monkeypatch: pytest.MonkeyPatch) -> None:
    """A multi-episode file is the present file of each item, and one bar."""

    policy = DecisionPolicy(QualityRegistry(), _profile(cutoff="bluray-1080p"))
    shared = _present("Show.S05E03E04.720p.HDTV-NTb", "hdtv-720p")
    presents = (shared, replace(shared, item_key="other"))

    def assess(title: str) -> ReleaseAssessment:
        return policy.assess(ReleaseContext(_parsed(title)), presents)

    alone = policy.assess(ReleaseContext(_parsed("Show.S05E03E04.720p.HDTV-NTb")), shared)
    parses = calls_of(monkeypatch, parse)
    assert assess("Show.S05E03E04.1080p.BluRay-NTb").accepted
    assert parses == [(shared.release_title,)]
    assert assess("Show.S05E03E04.720p.HDTV-NTb") == alone
    assert not alone.accepted


def test_item_files_round_trip_and_one_item_keeps_one_file(tmp_path: Path) -> None:
    files = _files(tmp_path)
    first = files.record(_present("Blade.Runner.1982.720p.HDTV-GRP", "hdtv-720p"))
    second = files.record(
        _present("Blade.Runner.1982.REPACK.1080p.BluRay-GRP", "bluray-1080p", score=75)
    )

    assert first.id == second.id
    assert files.get(TARGET, "default") == second
    assert files.list() == (second,)
    assert files.list(LibraryTarget("movie", "other")) == ()
    assert second.revision.is_repack
    # A write that does not say when the file was added (a rename, a rescan)
    # keeps the stored instant.
    added = datetime(2026, 10, 1, 12, tzinfo=UTC)
    files.record(replace(second, added=added))
    renamed = files.record(
        replace(
            second,
            path="/library/renamed.mkv",
            parts=(replace(second.parts[0], path="/library/renamed.mkv"),),
        )
    )
    assert renamed.path == "/library/renamed.mkv"
    assert renamed.added == added
    # A naive instant cannot be ordered against UTC ones, so it is refused.
    with pytest.raises(ValueError, match="must carry a time zone"):
        replace(second, added=added.replace(tzinfo=None))
    assert second.format_score == 75
    assert second.release_title == "Blade.Runner.1982.REPACK.1080p.BluRay-GRP"


def test_forgetting_a_file_and_a_whole_target(tmp_path: Path) -> None:
    files = _files(tmp_path)
    files.record(_present("Blade.Runner.1982.1080p.BluRay-GRP", "bluray-1080p"))

    files.forget(TARGET, "default")

    assert files.get(TARGET, "default") is None
    with pytest.raises(LookupError, match="no file is recorded"):
        files.forget(TARGET, "default")
    # Forgetting a target with nothing recorded is not an error: the caller is
    # asserting an end state, not deleting a row it has seen.
    files.forget_target(TARGET)
