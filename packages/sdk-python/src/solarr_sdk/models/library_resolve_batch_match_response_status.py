from typing import Literal

LibraryResolveBatchMatchResponseStatus = Literal[
    "available",
    "downloading",
    "monitored",
    "partly_available",
    "removing",
    "searching",
    "unmonitored",
]

LIBRARY_RESOLVE_BATCH_MATCH_RESPONSE_STATUS_VALUES: set[
    LibraryResolveBatchMatchResponseStatus
] = {
    "available",
    "downloading",
    "monitored",
    "partly_available",
    "removing",
    "searching",
    "unmonitored",
}


def check_library_resolve_batch_match_response_status(
    value: str,
) -> LibraryResolveBatchMatchResponseStatus:
    if value in LIBRARY_RESOLVE_BATCH_MATCH_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LIBRARY_RESOLVE_BATCH_MATCH_RESPONSE_STATUS_VALUES!r}"
    )
