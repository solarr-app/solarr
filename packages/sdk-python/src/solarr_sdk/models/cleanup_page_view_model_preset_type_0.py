from typing import Literal

CleanupPageViewModelPresetType0 = Literal[
    "all", "anime", "audiobooks", "movies", "series"
]

CLEANUP_PAGE_VIEW_MODEL_PRESET_TYPE_0_VALUES: set[CleanupPageViewModelPresetType0] = {
    "all",
    "anime",
    "audiobooks",
    "movies",
    "series",
}


def check_cleanup_page_view_model_preset_type_0(
    value: str,
) -> CleanupPageViewModelPresetType0:
    if value in CLEANUP_PAGE_VIEW_MODEL_PRESET_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CLEANUP_PAGE_VIEW_MODEL_PRESET_TYPE_0_VALUES!r}"
    )
