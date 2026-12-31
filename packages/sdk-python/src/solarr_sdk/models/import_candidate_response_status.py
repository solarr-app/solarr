from typing import Literal

ImportCandidateResponseStatus = Literal[
    "available", "disabled", "imported", "invalid_username", "username_taken"
]

IMPORT_CANDIDATE_RESPONSE_STATUS_VALUES: set[ImportCandidateResponseStatus] = {
    "available",
    "disabled",
    "imported",
    "invalid_username",
    "username_taken",
}


def check_import_candidate_response_status(value: str) -> ImportCandidateResponseStatus:
    if value in IMPORT_CANDIDATE_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {IMPORT_CANDIDATE_RESPONSE_STATUS_VALUES!r}"
    )
