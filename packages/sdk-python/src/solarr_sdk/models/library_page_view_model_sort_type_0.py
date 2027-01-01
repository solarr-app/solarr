from typing import Literal

LibraryPageViewModelSortType0 = Literal[
    "added",
    "aired",
    "author",
    "files",
    "items",
    "kind",
    "missing",
    "monitored",
    "narrator",
    "network",
    "path",
    "profile",
    "rating",
    "release",
    "runtime",
    "size",
    "status",
    "year",
]

LIBRARY_PAGE_VIEW_MODEL_SORT_TYPE_0_VALUES: set[LibraryPageViewModelSortType0] = {
    "added",
    "aired",
    "author",
    "files",
    "items",
    "kind",
    "missing",
    "monitored",
    "narrator",
    "network",
    "path",
    "profile",
    "rating",
    "release",
    "runtime",
    "size",
    "status",
    "year",
}


def check_library_page_view_model_sort_type_0(
    value: str,
) -> LibraryPageViewModelSortType0:
    if value in LIBRARY_PAGE_VIEW_MODEL_SORT_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LIBRARY_PAGE_VIEW_MODEL_SORT_TYPE_0_VALUES!r}"
    )
