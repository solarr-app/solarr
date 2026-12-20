from typing import Literal

RemovedItemFileResponseStatus = Literal[
    "already_missing", "deleted", "failed", "preserved"
]

REMOVED_ITEM_FILE_RESPONSE_STATUS_VALUES: set[RemovedItemFileResponseStatus] = {
    "already_missing",
    "deleted",
    "failed",
    "preserved",
}


def check_removed_item_file_response_status(
    value: str,
) -> RemovedItemFileResponseStatus:
    if value in REMOVED_ITEM_FILE_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {REMOVED_ITEM_FILE_RESPONSE_STATUS_VALUES!r}"
    )
