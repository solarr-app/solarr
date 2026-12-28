from typing import Literal

ItemFilePartResponseRole = Literal["primary", "supplemental"]

ITEM_FILE_PART_RESPONSE_ROLE_VALUES: set[ItemFilePartResponseRole] = {
    "primary",
    "supplemental",
}


def check_item_file_part_response_role(value: str) -> ItemFilePartResponseRole:
    if value in ITEM_FILE_PART_RESPONSE_ROLE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {ITEM_FILE_PART_RESPONSE_ROLE_VALUES!r}"
    )
