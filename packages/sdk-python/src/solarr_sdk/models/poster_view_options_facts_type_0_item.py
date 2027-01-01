from typing import Literal

PosterViewOptionsFactsType0Item = Literal[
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

POSTER_VIEW_OPTIONS_FACTS_TYPE_0_ITEM_VALUES: set[PosterViewOptionsFactsType0Item] = {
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


def check_poster_view_options_facts_type_0_item(
    value: str,
) -> PosterViewOptionsFactsType0Item:
    if value in POSTER_VIEW_OPTIONS_FACTS_TYPE_0_ITEM_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {POSTER_VIEW_OPTIONS_FACTS_TYPE_0_ITEM_VALUES!r}"
    )
