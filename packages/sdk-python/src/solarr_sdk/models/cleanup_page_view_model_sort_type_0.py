from typing import Literal

CleanupPageViewModelSortType0 = Literal["age", "size", "title"]

CLEANUP_PAGE_VIEW_MODEL_SORT_TYPE_0_VALUES: set[CleanupPageViewModelSortType0] = {
    "age",
    "size",
    "title",
}


def check_cleanup_page_view_model_sort_type_0(
    value: str,
) -> CleanupPageViewModelSortType0:
    if value in CLEANUP_PAGE_VIEW_MODEL_SORT_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CLEANUP_PAGE_VIEW_MODEL_SORT_TYPE_0_VALUES!r}"
    )
