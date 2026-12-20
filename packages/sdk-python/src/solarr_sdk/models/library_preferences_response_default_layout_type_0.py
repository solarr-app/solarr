from typing import Literal

LibraryPreferencesResponseDefaultLayoutType0 = Literal["list", "poster", "table"]

LIBRARY_PREFERENCES_RESPONSE_DEFAULT_LAYOUT_TYPE_0_VALUES: set[
    LibraryPreferencesResponseDefaultLayoutType0
] = {
    "list",
    "poster",
    "table",
}


def check_library_preferences_response_default_layout_type_0(
    value: str,
) -> LibraryPreferencesResponseDefaultLayoutType0:
    if value in LIBRARY_PREFERENCES_RESPONSE_DEFAULT_LAYOUT_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LIBRARY_PREFERENCES_RESPONSE_DEFAULT_LAYOUT_TYPE_0_VALUES!r}"
    )
