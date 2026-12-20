from typing import Literal

BlocklistPageViewModelPageSizeType0 = Literal[10, 25, 50, 100, 200]

BLOCKLIST_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES: set[
    BlocklistPageViewModelPageSizeType0
] = {
    10,
    25,
    50,
    100,
    200,
}


def check_blocklist_page_view_model_page_size_type_0(
    value: int,
) -> BlocklistPageViewModelPageSizeType0:
    if value in BLOCKLIST_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {BLOCKLIST_PAGE_VIEW_MODEL_PAGE_SIZE_TYPE_0_VALUES!r}"
    )
