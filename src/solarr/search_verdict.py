"""Why an automatic search chose nothing: briefly for a person, in full for the log.

The acquisition's message stays one short line. The search's log line adds how
many releases each gate turned down and the refused release that came closest,
so whoever debugs it can tell a profile that refuses every usable release from
an indexer problem.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping

from solarr.acquisition_judging import (
    INELIGIBLE_MESSAGES,
    Assessment,
    Graded,
    IneligibleIndexers,
)
from solarr.log_text import counted
from solarr.queue import RejectionCategory, SearchFailure

__all__ = ["failure_message", "refusal_detail", "search_failure", "unavailable_text"]

#: What follows the count of the releases each gate refused.
_REFUSED_FOR: Mapping[RejectionCategory, str] = {
    # This target's release: a pack too wide, or not aired yet.
    RejectionCategory.MISMATCH: "of a shape a search does not take",
    RejectionCategory.QUALITY: "in a quality not in the profile",
    RejectionCategory.LANGUAGE: "without the profile's language",
    RejectionCategory.FORMAT_SCORE: "below the custom-format minimum",
    RejectionCategory.NOT_UPGRADE: "no better than the present file",
    RejectionCategory.SIZE: "outside the size limits",
    RejectionCategory.SEEDERS: "below the minimum seeders",
    RejectionCategory.BLOCKLISTED: "blocklisted",
    RejectionCategory.DOWNLOADING: "for items already downloading",
    RejectionCategory.OTHER: "for other reasons",
}
_FOREIGN = "for other titles or episodes"
#: Refusals that are the closest only when there is no other, the lowest last.
_LAST_RESORT: Mapping[RejectionCategory, int] = {
    RejectionCategory.MISMATCH: -1,
    RejectionCategory.BLOCKLISTED: -2,
}


def unavailable_text(assessment: Assessment, indexer_name: Callable[[str], str]) -> str:
    """The indexers that gave no answer, by name, each with the end of its back-off."""

    until = dict(assessment.backed_off)
    return ", ".join(
        f"{indexer_name(key)} (backed off until {until[key].isoformat(timespec='seconds')})"
        if key in until
        else indexer_name(key)
        for key in assessment.unavailable
    )


def search_failure(assessment: Assessment) -> SearchFailure:
    """Why the search would choose nothing: the one classification, read by
    callers as the code and shown to people as ``failure_message``."""

    if not assessment.eligible:
        return SearchFailure.NO_ELIGIBLE_INDEXERS
    if assessment.unavailable and len(assessment.unavailable) == assessment.provider_count:
        return SearchFailure.INDEXERS_UNAVAILABLE
    if assessment.searched:
        return SearchFailure.NOTHING_ACCEPTED
    return SearchFailure.NO_CANDIDATES


def failure_message(
    assessment: Assessment, failure: SearchFailure, indexer_name: Callable[[str], str]
) -> str:
    if failure is SearchFailure.INDEXERS_UNAVAILABLE:
        # Here the indexers are the reason, so they are named (ADR-0059).
        return f"all eligible indexers unavailable: {unavailable_text(assessment, indexer_name)}"
    if failure is SearchFailure.NO_ELIGIBLE_INDEXERS:
        message = INELIGIBLE_MESSAGES[assessment.ineligible or IneligibleIndexers.TAGS]
    elif failure is SearchFailure.NOTHING_ACCEPTED:
        message = f"{counted(len(assessment.graded), 'release')} found, none accepted"
    else:
        message = "no indexer returned candidates"
    if assessment.unavailable:
        message += (
            f"; {len(assessment.unavailable)} of "
            f"{counted(assessment.provider_count, 'indexer')} unavailable"
        )
    return message


def refusal_detail(assessment: Assessment) -> str:
    """What refused the releases, and the closest of them, for the log line."""

    refused = [entry for entry in assessment.graded if entry.grade is None]
    reasons = Counter(
        _REFUSED_FOR[entry.category or RejectionCategory.OTHER] if entry.claims_target else _FOREIGN
        for entry in refused
    )
    detail = ", ".join(f"{count} {reason}" for reason, count in reasons.most_common())
    closest = _closest(assessment)
    if closest is not None:
        detail += f"; closest: {closest.release.title}, {closest.reason}"
    return detail


def _closest(assessment: Assessment) -> Graded | None:
    """The refused release for a requested item that was nearest to being taken.

    By the profile's own order: its quality, then its custom-format score, then
    the refused list's order (``_ordered``: seeders, size). A release refused for
    its shape comes after those: no profile change would take a season pack for
    one episode. A blocklisted one comes last, since a person turned it down.
    """

    policy = assessment.policy

    def standing(entry: Graded) -> tuple[int, int]:
        rank = None if entry.quality is None else policy.profile.rank(entry.quality)
        return (
            _LAST_RESORT.get(entry.category or RejectionCategory.OTHER, 0),
            -1 if rank is None else rank,
        )

    ours = [entry for entry in assessment.graded if entry.grade is None and entry.claims_target]
    if not ours:
        return None
    best = max(map(standing, ours))
    # Scoring parses the title, so only the releases it can separate are scored.
    return max(
        (entry for entry in ours if standing(entry) == best),
        key=lambda entry: policy.title_score(entry.release.title, entry.release.size)[0],
    )
