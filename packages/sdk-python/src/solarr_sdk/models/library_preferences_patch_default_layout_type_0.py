from typing import Literal

LibraryPreferencesPatchDefaultLayoutType0 = Literal["list", "poster", "table"]

LIBRARY_PREFERENCES_PATCH_DEFAULT_LAYOUT_TYPE_0_VALUES: set[
    LibraryPreferencesPatchDefaultLayoutType0
] = {
    "list",
    "poster",
    "table",
}


def check_library_preferences_patch_default_layout_type_0(
    value: str,
) -> LibraryPreferencesPatchDefaultLayoutType0:
    if value in LIBRARY_PREFERENCES_PATCH_DEFAULT_LAYOUT_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LIBRARY_PREFERENCES_PATCH_DEFAULT_LAYOUT_TYPE_0_VALUES!r}"
    )
