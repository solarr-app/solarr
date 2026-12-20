from typing import Literal

TitleRemovedResponseKind = Literal["movie", "series"]

TITLE_REMOVED_RESPONSE_KIND_VALUES: set[TitleRemovedResponseKind] = {
    "movie",
    "series",
}


def check_title_removed_response_kind(value: str) -> TitleRemovedResponseKind:
    if value in TITLE_REMOVED_RESPONSE_KIND_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {TITLE_REMOVED_RESPONSE_KIND_VALUES!r}"
    )
