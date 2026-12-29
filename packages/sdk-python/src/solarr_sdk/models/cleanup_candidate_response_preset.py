from typing import Literal

CleanupCandidateResponsePreset = Literal["anime", "audiobooks", "movies", "series"]

CLEANUP_CANDIDATE_RESPONSE_PRESET_VALUES: set[CleanupCandidateResponsePreset] = {
    "anime",
    "audiobooks",
    "movies",
    "series",
}


def check_cleanup_candidate_response_preset(
    value: str,
) -> CleanupCandidateResponsePreset:
    if value in CLEANUP_CANDIDATE_RESPONSE_PRESET_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CLEANUP_CANDIDATE_RESPONSE_PRESET_VALUES!r}"
    )
