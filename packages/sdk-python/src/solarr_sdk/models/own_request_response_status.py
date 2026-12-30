from typing import Literal

OwnRequestResponseStatus = Literal[
    "available",
    "downloading",
    "not_found_yet",
    "not_out_yet",
    "on_hold",
    "partly_available",
    "removed",
    "searching",
]

OWN_REQUEST_RESPONSE_STATUS_VALUES: set[OwnRequestResponseStatus] = {
    "available",
    "downloading",
    "not_found_yet",
    "not_out_yet",
    "on_hold",
    "partly_available",
    "removed",
    "searching",
}


def check_own_request_response_status(value: str) -> OwnRequestResponseStatus:
    if value in OWN_REQUEST_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {OWN_REQUEST_RESPONSE_STATUS_VALUES!r}"
    )
