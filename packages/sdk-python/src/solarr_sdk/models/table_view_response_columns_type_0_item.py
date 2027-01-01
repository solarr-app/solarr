from typing import Literal

TableViewResponseColumnsType0Item = Literal[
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

TABLE_VIEW_RESPONSE_COLUMNS_TYPE_0_ITEM_VALUES: set[
    TableViewResponseColumnsType0Item
] = {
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


def check_table_view_response_columns_type_0_item(
    value: str,
) -> TableViewResponseColumnsType0Item:
    if value in TABLE_VIEW_RESPONSE_COLUMNS_TYPE_0_ITEM_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {TABLE_VIEW_RESPONSE_COLUMNS_TYPE_0_ITEM_VALUES!r}"
    )
