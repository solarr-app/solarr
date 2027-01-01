from typing import Literal

RequestCandidateResponseCoverAspect = Literal["poster", "square"]

REQUEST_CANDIDATE_RESPONSE_COVER_ASPECT_VALUES: set[
    RequestCandidateResponseCoverAspect
] = {
    "poster",
    "square",
}


def check_request_candidate_response_cover_aspect(
    value: str,
) -> RequestCandidateResponseCoverAspect:
    if value in REQUEST_CANDIDATE_RESPONSE_COVER_ASPECT_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {REQUEST_CANDIDATE_RESPONSE_COVER_ASPECT_VALUES!r}"
    )
