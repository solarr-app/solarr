from typing import Literal

CleanupPageViewModelDirectionType0 = Literal["asc", "desc"]

CLEANUP_PAGE_VIEW_MODEL_DIRECTION_TYPE_0_VALUES: set[
    CleanupPageViewModelDirectionType0
] = {
    "asc",
    "desc",
}


def check_cleanup_page_view_model_direction_type_0(
    value: str,
) -> CleanupPageViewModelDirectionType0:
    if value in CLEANUP_PAGE_VIEW_MODEL_DIRECTION_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CLEANUP_PAGE_VIEW_MODEL_DIRECTION_TYPE_0_VALUES!r}"
    )
