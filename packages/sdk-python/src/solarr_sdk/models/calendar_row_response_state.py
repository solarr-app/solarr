from typing import Literal

CalendarRowResponseState = Literal[
    "awaiting", "missing", "not_monitored", "present", "upcoming"
]

CALENDAR_ROW_RESPONSE_STATE_VALUES: set[CalendarRowResponseState] = {
    "awaiting",
    "missing",
    "not_monitored",
    "present",
    "upcoming",
}


def check_calendar_row_response_state(value: str) -> CalendarRowResponseState:
    if value in CALENDAR_ROW_RESPONSE_STATE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CALENDAR_ROW_RESPONSE_STATE_VALUES!r}"
    )
