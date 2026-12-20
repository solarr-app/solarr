from typing import Literal

CleanupCandidateResponseStatus = Literal[
    "ambiguous",
    "candidate",
    "excluded",
    "protected",
    "stale",
    "unavailable",
    "unknown",
    "unmatched",
    "watched",
    "young",
]

CLEANUP_CANDIDATE_RESPONSE_STATUS_VALUES: set[CleanupCandidateResponseStatus] = {
    "ambiguous",
    "candidate",
    "excluded",
    "protected",
    "stale",
    "unavailable",
    "unknown",
    "unmatched",
    "watched",
    "young",
}


def check_cleanup_candidate_response_status(
    value: str,
) -> CleanupCandidateResponseStatus:
    if value in CLEANUP_CANDIDATE_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CLEANUP_CANDIDATE_RESPONSE_STATUS_VALUES!r}"
    )
