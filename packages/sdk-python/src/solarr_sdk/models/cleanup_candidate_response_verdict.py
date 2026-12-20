from typing import Literal

CleanupCandidateResponseVerdict = Literal[
    "ambiguous", "candidate", "protected", "unknown", "unmatched", "watched", "young"
]

CLEANUP_CANDIDATE_RESPONSE_VERDICT_VALUES: set[CleanupCandidateResponseVerdict] = {
    "ambiguous",
    "candidate",
    "protected",
    "unknown",
    "unmatched",
    "watched",
    "young",
}


def check_cleanup_candidate_response_verdict(
    value: str,
) -> CleanupCandidateResponseVerdict:
    if value in CLEANUP_CANDIDATE_RESPONSE_VERDICT_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CLEANUP_CANDIDATE_RESPONSE_VERDICT_VALUES!r}"
    )
