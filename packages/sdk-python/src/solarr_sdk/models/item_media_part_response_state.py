from typing import Literal

ItemMediaPartResponseState = Literal[
    "analysed", "failed", "missing", "off", "pending", "skipped"
]

ITEM_MEDIA_PART_RESPONSE_STATE_VALUES: set[ItemMediaPartResponseState] = {
    "analysed",
    "failed",
    "missing",
    "off",
    "pending",
    "skipped",
}


def check_item_media_part_response_state(value: str) -> ItemMediaPartResponseState:
    if value in ITEM_MEDIA_PART_RESPONSE_STATE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {ITEM_MEDIA_PART_RESPONSE_STATE_VALUES!r}"
    )
