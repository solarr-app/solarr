from typing import Literal

ListViewResponseFactsType0Item = Literal[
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

LIST_VIEW_RESPONSE_FACTS_TYPE_0_ITEM_VALUES: set[ListViewResponseFactsType0Item] = {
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


def check_list_view_response_facts_type_0_item(
    value: str,
) -> ListViewResponseFactsType0Item:
    if value in LIST_VIEW_RESPONSE_FACTS_TYPE_0_ITEM_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LIST_VIEW_RESPONSE_FACTS_TYPE_0_ITEM_VALUES!r}"
    )
