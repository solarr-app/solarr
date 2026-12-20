from typing import Literal

EntryLevel = Literal["error", "info", "warning"]

ENTRY_LEVEL_VALUES: set[EntryLevel] = {
    "error",
    "info",
    "warning",
}


def check_entry_level(value: str) -> EntryLevel:
    if value in ENTRY_LEVEL_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {ENTRY_LEVEL_VALUES!r}"
    )
