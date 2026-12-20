from typing import Literal

NoticePreferencesResponseMutedItem = Literal["grabbed", "imported"]

NOTICE_PREFERENCES_RESPONSE_MUTED_ITEM_VALUES: set[
    NoticePreferencesResponseMutedItem
] = {
    "grabbed",
    "imported",
}


def check_notice_preferences_response_muted_item(
    value: str,
) -> NoticePreferencesResponseMutedItem:
    if value in NOTICE_PREFERENCES_RESPONSE_MUTED_ITEM_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {NOTICE_PREFERENCES_RESPONSE_MUTED_ITEM_VALUES!r}"
    )
