from typing import Literal

PosterViewResponseSizeType0 = Literal["large", "medium", "small"]

POSTER_VIEW_RESPONSE_SIZE_TYPE_0_VALUES: set[PosterViewResponseSizeType0] = {
    "large",
    "medium",
    "small",
}


def check_poster_view_response_size_type_0(value: str) -> PosterViewResponseSizeType0:
    if value in POSTER_VIEW_RESPONSE_SIZE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {POSTER_VIEW_RESPONSE_SIZE_TYPE_0_VALUES!r}"
    )
