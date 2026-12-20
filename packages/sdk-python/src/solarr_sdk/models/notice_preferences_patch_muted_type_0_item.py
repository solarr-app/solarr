from typing import Literal

NoticePreferencesPatchMutedType0Item = Literal["grabbed", "imported"]

NOTICE_PREFERENCES_PATCH_MUTED_TYPE_0_ITEM_VALUES: set[
    NoticePreferencesPatchMutedType0Item
] = {
    "grabbed",
    "imported",
}


def check_notice_preferences_patch_muted_type_0_item(
    value: str,
) -> NoticePreferencesPatchMutedType0Item:
    if value in NOTICE_PREFERENCES_PATCH_MUTED_TYPE_0_ITEM_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {NOTICE_PREFERENCES_PATCH_MUTED_TYPE_0_ITEM_VALUES!r}"
    )
