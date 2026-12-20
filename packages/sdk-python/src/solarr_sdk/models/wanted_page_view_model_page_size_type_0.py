from typing import Literal

WantedPageViewModelPageSizeType0 = Literal[10, 25, 50, 100, 200]

WANTED_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES: set[
    WantedPageViewModelPageSizeType0
] = {
    10,
    25,
    50,
    100,
    200,
}


def check_wanted_page_view_model_page_size_type_0(
    value: int,
) -> WantedPageViewModelPageSizeType0:
    if value in WANTED_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {WANTED_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES!r}"
    )
