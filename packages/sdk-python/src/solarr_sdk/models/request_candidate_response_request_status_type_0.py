from typing import Literal

RequestCandidateResponseRequestStatusType0 = Literal[
    "available",
    "downloading",
    "not_found_yet",
    "not_out_yet",
    "on_hold",
    "partly_available",
    "removed",
    "searching",
]

REQUEST_CANDIDATE_RESPONSE_REQUEST_STATUS_TYPE_0_VALUES: set[
    RequestCandidateResponseRequestStatusType0
] = {
    "available",
    "downloading",
    "not_found_yet",
    "not_out_yet",
    "on_hold",
    "partly_available",
    "removed",
    "searching",
}


def check_request_candidate_response_request_status_type_0(
    value: str,
) -> RequestCandidateResponseRequestStatusType0:
    if value in REQUEST_CANDIDATE_RESPONSE_REQUEST_STATUS_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {REQUEST_CANDIDATE_RESPONSE_REQUEST_STATUS_TYPE_0_VALUES!r}"
    )
