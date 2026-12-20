from typing import Literal

QueuePageViewModelPageSizeType0 = Literal[10, 25, 50, 100, 200]

QUEUE_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES: set[QueuePageViewModelPageSizeType0] = {
    10,
    25,
    50,
    100,
    200,
}


def check_queue_page_view_model_page_size_type_0(
    value: int,
) -> QueuePageViewModelPageSizeType0:
    if value in QUEUE_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {QUEUE_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES!r}"
    )
