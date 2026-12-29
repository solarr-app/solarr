from typing import Literal

ListedRequestResponseStatus = Literal[
    "available",
    "downloading",
    "not_found_yet",
    "not_out_yet",
    "on_hold",
    "partly_available",
    "removed",
    "searching",
]

LISTED_REQUEST_RESPONSE_STATUS_VALUES: set[ListedRequestResponseStatus] = {
    "available",
    "downloading",
    "not_found_yet",
    "not_out_yet",
    "on_hold",
    "partly_available",
    "removed",
    "searching",
}


def check_listed_request_response_status(value: str) -> ListedRequestResponseStatus:
    if value in LISTED_REQUEST_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LISTED_REQUEST_RESPONSE_STATUS_VALUES!r}"
    )
