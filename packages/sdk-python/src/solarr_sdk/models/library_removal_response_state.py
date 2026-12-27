from typing import Literal

LibraryRemovalResponseState = Literal["finished", "running"]

LIBRARY_REMOVAL_RESPONSE_STATE_VALUES: set[LibraryRemovalResponseState] = {
    "finished",
    "running",
}


def check_library_removal_response_state(value: str) -> LibraryRemovalResponseState:
    if value in LIBRARY_REMOVAL_RESPONSE_STATE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LIBRARY_REMOVAL_RESPONSE_STATE_VALUES!r}"
    )
