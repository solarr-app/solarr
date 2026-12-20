from typing import Literal

FileRemovalOutcomeResponseStatus = Literal[
    "already_missing", "deleted", "failed", "preserved"
]

FILE_REMOVAL_OUTCOME_RESPONSE_STATUS_VALUES: set[FileRemovalOutcomeResponseStatus] = {
    "already_missing",
    "deleted",
    "failed",
    "preserved",
}


def check_file_removal_outcome_response_status(
    value: str,
) -> FileRemovalOutcomeResponseStatus:
    if value in FILE_REMOVAL_OUTCOME_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {FILE_REMOVAL_OUTCOME_RESPONSE_STATUS_VALUES!r}"
    )
