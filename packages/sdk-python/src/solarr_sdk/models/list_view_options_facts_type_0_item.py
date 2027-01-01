from typing import Literal

ListViewOptionsFactsType0Item = Literal[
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

LIST_VIEW_OPTIONS_FACTS_TYPE_0_ITEM_VALUES: set[ListViewOptionsFactsType0Item] = {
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


def check_list_view_options_facts_type_0_item(
    value: str,
) -> ListViewOptionsFactsType0Item:
    if value in LIST_VIEW_OPTIONS_FACTS_TYPE_0_ITEM_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LIST_VIEW_OPTIONS_FACTS_TYPE_0_ITEM_VALUES!r}"
    )
