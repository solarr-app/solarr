from typing import Literal

ActivityEventResponseKind = Literal["failed", "grabbed", "imported", "searching"]

ACTIVITY_EVENT_RESPONSE_KIND_VALUES: set[ActivityEventResponseKind] = {
    "failed",
    "grabbed",
    "imported",
    "searching",
}


def check_activity_event_response_kind(value: str) -> ActivityEventResponseKind:
    if value in ACTIVITY_EVENT_RESPONSE_KIND_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {ACTIVITY_EVENT_RESPONSE_KIND_VALUES!r}"
    )
