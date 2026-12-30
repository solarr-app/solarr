"""Custom-format specifications, score arithmetic, and their persistence."""

from __future__ import annotations

import re
import uuid
from dataclasses import replace
from importlib import import_module
from typing import override

import pytest

from solarr.files.records import ItemFile
from solarr.media import LibraryTarget
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import (
    CustomFormat,
    EditionSpecification,
    LanguageSpecification,
    ReleaseContext,
    ReleaseGroupSpecification,
    ReleaseTitleSpecification,
    ResolutionSpecification,
    SizeSpecification,
    SourceSpecification,
    Specification,
    SpecificationKind,
    format_score,
    specification,
)
from solarr.quality.definitions import (
    DEFAULT_PROFILE,
    QualityGroup,
    QualityProfile,
    QualityRegistry,
)
from solarr.queue import RejectionCategory
from solarr_parser import Language, Resolution, Revision, Source, parse

from .conftest import calls_of


def _context(release_title: str, size: int | None = None) -> ReleaseContext:
    parsed = parse(release_title)
    assert parsed is not None
    return ReleaseContext(parsed, size)


def _format(key: str, *specifications: Specification, enabled: bool = True) -> CustomFormat:
    return CustomFormat(None, key, key.upper(), specifications, enabled)


def test_each_specification_kind_reads_the_attribute_it_names() -> None:
    context = _context("Blade.Runner.1982.Directors.Cut.1080p.BluRay.x264-GRP", 8_000_000_000)

    assert ReleaseTitleSpecification("x264").satisfied_by(context)
    assert ReleaseGroupSpecification("^grp$").satisfied_by(context)
    assert EditionSpecification("director").satisfied_by(context)
    assert SourceSpecification(Source.BLURAY).satisfied_by(context)
    assert ResolutionSpecification(Resolution.R1080).satisfied_by(context)
    assert SizeSpecification(1, 10_000_000_000).satisfied_by(context)
    assert not SizeSpecification(1, 100).satisfied_by(context)
    assert not ResolutionSpecification(Resolution.R720).satisfied_by(context)


def test_absent_attributes_never_satisfy_a_specification() -> None:
    context = _context("Blade.Runner.1982.1080p.BluRay.x264")

    # No group, no edition, no known size: each is "unknown", never a match,
    # so a negated specification cannot turn ignorance into a qualification.
    assert not ReleaseGroupSpecification(".*").satisfied_by(context)
    assert not EditionSpecification(".*").satisfied_by(context)
    assert not SizeSpecification(0, 10**12).satisfied_by(context)


def test_a_negated_specification_matches_when_its_test_fails() -> None:
    context = _context("Blade.Runner.1982.1080p.BluRay.x264-GRP")

    assert _format("no-x265", ReleaseTitleSpecification("x265", negate=True)).matches(context)
    assert not _format("no-x264", ReleaseTitleSpecification("x264", negate=True)).matches(context)


def test_specifications_of_one_kind_are_alternatives_and_kinds_are_required_together() -> None:
    context = _context("Blade.Runner.1982.1080p.BluRay.x265-GRP")

    alternatives = _format(
        "hevc",
        ReleaseTitleSpecification("x265"),
        ReleaseTitleSpecification("hevc"),
    )
    assert alternatives.matches(context)

    across_kinds = _format(
        "hevc-webdl",
        ReleaseTitleSpecification("x265"),
        SourceSpecification(Source.WEBDL),
    )
    assert not across_kinds.matches(context)


def test_a_required_specification_vetoes_even_when_a_sibling_matched() -> None:
    context = _context("Blade.Runner.1982.1080p.BluRay.x265-GRP")

    item = _format(
        "hevc-remux-only",
        ReleaseTitleSpecification("x265"),
        ReleaseTitleSpecification("remux", required=True),
    )

    assert not item.matches(context)


def test_a_format_with_no_specification_is_refused() -> None:
    with pytest.raises(ValueError, match="no specification"):
        CustomFormat(None, "empty", "Empty", ())


def test_scores_sum_over_matching_formats_and_report_which_matched() -> None:
    context = _context("Blade.Runner.1982.1080p.BluRay.x265-GRP")
    formats = (
        _format("hevc", ReleaseTitleSpecification("x265")),
        _format("grp", ReleaseGroupSpecification("^grp$")),
        _format("unscored", ReleaseTitleSpecification("x265")),
        _format("cam", SourceSpecification(Source.CAM)),
        _format("disabled", ReleaseTitleSpecification("x265"), enabled=False),
    )

    total, matched = format_score(formats, {"hevc": 100, "grp": -30, "cam": 500}, context)

    assert total == 70
    assert matched == ("hevc", "grp", "unscored")


def test_the_policy_rejects_a_release_below_the_profile_minimum_score() -> None:
    profile = QualityProfile(
        None,
        DEFAULT_PROFILE.key,
        DEFAULT_PROFILE.name,
        DEFAULT_PROFILE.groups,
        None,
        {"junk": -100, "hevc": 40},
        0,
    )
    policy = DecisionPolicy(
        QualityRegistry(),
        profile,
        (
            _format("junk", ReleaseTitleSpecification("x264")),
            _format("hevc", ReleaseTitleSpecification("x265")),
        ),
    )

    rejected = policy.assess(_context("Blade.Runner.1982.1080p.BluRay.x264-GRP"))
    accepted = policy.assess(_context("Blade.Runner.1982.1080p.BluRay.x265-GRP"))

    assert not rejected.accepted
    assert rejected.reason == (
        "custom-format score -100 (formats junk) is below the 0 profile 'Any' requires"
    )
    assert rejected.category is RejectionCategory.FORMAT_SCORE
    assert accepted.accepted
    assert accepted.reason == "accepted as Bluray-1080p scoring 40 with formats hevc"


def test_specifications_rebuild_from_their_stored_parameters() -> None:
    original: tuple[Specification, ...] = (
        ReleaseTitleSpecification("x26[45]", negate=True, required=True),
        LanguageSpecification(Language.FRENCH),
        ResolutionSpecification(Resolution.R2160),
        SizeSpecification(1, 2),
    )

    for entry in original:
        rebuilt = specification(
            entry.kind, entry.parameters(), negate=entry.negate, required=entry.required
        )
        assert rebuilt == entry


def test_unexpected_specification_parameters_are_refused() -> None:
    with pytest.raises(ValueError, match="unexpected release-title parameters: flavour"):
        specification(SpecificationKind.RELEASE_TITLE, {"pattern": "x264", "flavour": "vanilla"})


def test_an_uncompilable_pattern_is_refused_at_construction() -> None:
    with pytest.raises(ValueError, match="invalid release title pattern"):
        ReleaseTitleSpecification("x264(")


def test_scoring_does_not_recompile_patterns_past_the_re_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Imported format sets hold more patterns than ``re`` caches.

    ``re`` keeps 512 compiled patterns, so scoring against more recompiled every
    one of them for every release, which held the wanted list for ten minutes
    on a real library. Compiles are counted rather than timed, where ``re``
    itself compiles: ``re.search`` and friends never pass through ``re.compile``.
    """

    salt = uuid.uuid4().hex  # Patterns no earlier test compiled.
    formats = tuple(
        _format(f"f{index}", ReleaseTitleSpecification(rf"\bgrp{salt}{index}\b"))
        for index in range(600)
    )
    contexts = [_context(f"Blade.Runner.1982.1080p.BluRay.x26{digit}-GRP") for digit in (4, 5, 4)]
    compiles: list[str] = []
    compiler = import_module("re._compiler")
    original = compiler.compile

    def counting(pattern: str, flags: int = 0) -> re.Pattern[str]:
        compiles.append(pattern)
        return original(pattern, flags)

    monkeypatch.setattr(compiler, "compile", counting)
    # The count sees a pattern compiled by any route, or this proves nothing.
    assert re.search(f"{salt}-through-search", "text") is None
    assert compiles == [f"{salt}-through-search"]
    compiles.clear()

    for context in contexts:
        assert format_score(formats, {}, context) == (0, ())

    assert [pattern for pattern in compiles if salt in pattern] == []


def test_a_file_below_the_cutoff_quality_is_not_scored(monkeypatch: pytest.MonkeyPatch) -> None:
    """No score can lift a quality below the cutoff: nothing parsed or computed."""

    evaluated: list[str] = []
    parses = calls_of(monkeypatch, parse)

    class Observed(ReleaseTitleSpecification):
        @override
        def satisfied_by(self, context: ReleaseContext) -> bool:
            evaluated.append(context.interpretation.release_title)
            return super().satisfied_by(context)

    registry = QualityRegistry()
    policy = DecisionPolicy(
        registry,
        QualityProfile(
            None,
            "scored",
            "Scored",
            (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",))),
            cutoff="bluray-1080p",
        ),
        (_format("hevc", Observed("x265")),),
    )
    present = ItemFile(
        None,
        LibraryTarget("movie", "blade-runner"),
        "default",
        "/movies/Blade Runner.mkv",
        "hdtv-720p",
        Revision(),
        release_title="Blade.Runner.1982.720p.HDTV.x265-GRP",
    )

    assert policy.cutoff_grade(present) == (False, registry.get("hdtv-720p"))
    assert not policy.meets_cutoff(present)
    assert evaluated == []
    assert parses == []

    # A file at the cutoff reaches both, so the empty lists above are answers.
    policy.cutoff_grade(replace(present, quality="bluray-1080p"))
    assert evaluated == [present.release_title]
    assert parses == [(present.release_title,)]
