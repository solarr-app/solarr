from typing import Literal

ItemMediaResponseState = Literal[
    "analysed", "failed", "missing", "off", "pending", "skipped"
]

ITEM_MEDIA_RESPONSE_STATE_VALUES: set[ItemMediaResponseState] = {
    "analysed",
    "failed",
    "missing",
    "off",
    "pending",
    "skipped",
}


def check_item_media_response_state(value: str) -> ItemMediaResponseState:
    if value in ITEM_MEDIA_RESPONSE_STATE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {ITEM_MEDIA_RESPONSE_STATE_VALUES!r}"
    )
