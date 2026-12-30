"""Native JSON payload projections for quality."""

from __future__ import annotations

from collections.abc import Mapping

from solarr.media import LibraryTarget, TargetPresentation
from solarr.policy.formats import CustomFormat, FormatVerdict, ReleaseContext, Specification
from solarr.quality.definitions import QualityDefinition, QualityProfile
from solarr_parser import Source


def quality_definition_payload(definition: QualityDefinition) -> dict[str, object]:
    return {
        "id": definition.id,
        "name": definition.name,
        "domain": definition.domain,
        "source": definition.source.value
        if definition.source is not None
        else Source.UNKNOWN.value,
        "resolutions": [int(resolution) for resolution in definition.resolutions],
        "modifier": definition.modifier.value,
    }


def quality_profile_payload(profile: QualityProfile) -> dict[str, object]:
    return {
        "id": profile.id,
        "key": profile.key,
        "name": profile.name,
        "domain": profile.domain,
        "groups": [list(group.definition_ids) for group in profile.groups],
        "language": profile.language.value if profile.language is not None else None,
        "format_scores": dict(sorted(profile.format_scores.items())),
        "min_format_score": profile.min_format_score,
        "cutoff": profile.cutoff,
        "cutoff_format_score": profile.cutoff_format_score,
        "upgrade_allowed": profile.upgrade_allowed,
        "min_upgrade_format_score": profile.min_upgrade_format_score,
    }


def specification_payload(entry: Specification) -> dict[str, object]:
    return {
        "kind": entry.kind.value,
        "parameters": dict(entry.parameters()),
        "negate": entry.negate,
        "required": entry.required,
        # Carried, not interpreted: upstream names each specification and a
        # client's round trip has to get its own name back (ADR-0028 Decision 12).
        "label": entry.label,
    }


def custom_format_payload(item: CustomFormat) -> dict[str, object]:
    return {
        "id": item.id,
        "key": item.key,
        "name": item.name,
        "enabled": item.enabled,
        "include_when_renaming": item.include_when_renaming,
        "media_kinds": sorted(item.media_kinds),
        "specifications": [specification_payload(entry) for entry in item.specifications],
    }


def format_test_payload(
    context: ReleaseContext,
    verdicts: tuple[FormatVerdict, ...],
    scores: Mapping[str, int] | None,
    profile_key: str | None,
    assumed_for: TargetPresentation | None = None,
) -> dict[str, object]:
    """What every stored format said about one release, and what it scored.

    ``assumed_for`` is the title whose original language the context carries.

    A test is an explanation, not a decision: nothing here is stored, and the
    release is described by exactly the attributes a specification is allowed
    to test, so a reader can see whether a surprising verdict came from the
    format or from how the title parsed.

    ``score`` is the profile's arithmetic when a profile was named and ``None``
    when none was — a total of zero and "no profile scores these" are different
    answers, and a tester that printed ``0`` for both would be lying about one.
    """

    release = context.interpretation
    return {
        "title": release.release_title,
        "profile": profile_key,
        "size": context.size,
        "release": {
            "title": release.title,
            "year": release.year,
            "source": release.quality.source.value,
            "resolution": int(release.quality.resolution),
            "modifier": release.quality.modifier.value,
            "languages": [language.value for language in release.languages],
            "subtitle_languages": [language.value for language in release.subtitle_languages],
            "release_group": release.release_group,
            "edition": release.edition,
        },
        "assumed_language": (
            None
            if assumed_for is None or context.languages == release.languages
            else {
                "language": context.languages[0].value,
                "target": f"{assumed_for.target.owner}/{assumed_for.target.key}",
                "title": assumed_for.title,
            }
        ),
        "score": (
            None
            if scores is None
            else sum(
                scores.get(verdict.format.key, 0)
                for verdict in verdicts
                if verdict.format.enabled and verdict.matched
            )
        ),
        "formats": [format_verdict_payload(verdict, scores) for verdict in verdicts],
    }


def format_verdict_payload(
    verdict: FormatVerdict, scores: Mapping[str, int] | None
) -> dict[str, object]:
    """One format's outcome, with each of its own tests answered."""

    item = verdict.format
    return {
        "key": item.key,
        "name": item.name,
        "enabled": item.enabled,
        "matched": verdict.matched,
        # What this format contributes under the named profile. A matched
        # format the profile does not score reads 0; every format reads None
        # when no profile was named, because nothing scored it at all.
        "score": None if scores is None else scores.get(item.key, 0),
        "specifications": [
            {**specification_payload(outcome.specification), "matched": outcome.matched}
            for outcome in verdict.specifications
        ],
    }


def quality_assignment_payload(
    target: LibraryTarget, assigned: str | None, effective: QualityProfile
) -> dict[str, object]:
    """What profile a target uses, and whether that was chosen or inherited."""

    return {
        "target": f"{target.owner}/{target.key}",
        "assigned": assigned,
        "effective": quality_profile_payload(effective),
    }
