from typing import Literal

CleanupPageViewModelPageSizeType0 = Literal[10, 25, 50, 100, 200]

CLEANUP_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES: set[
    CleanupPageViewModelPageSizeType0
] = {
    10,
    25,
    50,
    100,
    200,
}


def check_cleanup_page_view_model_page_size_type_0(
    value: int,
) -> CleanupPageViewModelPageSizeType0:
    if value in CLEANUP_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CLEANUP_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES!r}"
    )
