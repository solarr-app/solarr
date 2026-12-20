from typing import Literal

HistoryPageViewModelPageSizeType0 = Literal[10, 25, 50, 100, 200]

HISTORY_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES: set[
    HistoryPageViewModelPageSizeType0
] = {
    10,
    25,
    50,
    100,
    200,
}


def check_history_page_view_model_page_size_type_0(
    value: int,
) -> HistoryPageViewModelPageSizeType0:
    if value in HISTORY_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {HISTORY_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES!r}"
    )
