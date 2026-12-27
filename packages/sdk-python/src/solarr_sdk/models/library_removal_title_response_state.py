from typing import Literal

LibraryRemovalTitleResponseState = Literal["failed", "pending", "removed", "removing"]

LIBRARY_REMOVAL_TITLE_RESPONSE_STATE_VALUES: set[LibraryRemovalTitleResponseState] = {
    "failed",
    "pending",
    "removed",
    "removing",
}


def check_library_removal_title_response_state(
    value: str,
) -> LibraryRemovalTitleResponseState:
    if value in LIBRARY_REMOVAL_TITLE_RESPONSE_STATE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LIBRARY_REMOVAL_TITLE_RESPONSE_STATE_VALUES!r}"
    )
