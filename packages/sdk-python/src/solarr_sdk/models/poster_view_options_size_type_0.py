from typing import Literal

PosterViewOptionsSizeType0 = Literal["large", "medium", "small"]

POSTER_VIEW_OPTIONS_SIZE_TYPE_0_VALUES: set[PosterViewOptionsSizeType0] = {
    "large",
    "medium",
    "small",
}


def check_poster_view_options_size_type_0(value: str) -> PosterViewOptionsSizeType0:
    if value in POSTER_VIEW_OPTIONS_SIZE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {POSTER_VIEW_OPTIONS_SIZE_TYPE_0_VALUES!r}"
    )
