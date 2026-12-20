from typing import Literal

CalendarPageViewModelDaysType0 = Literal[7, 14, 30]

CALENDAR_PAGE_VIEW_MODEL_DAYS_TYPE_0_VALUES: set[CalendarPageViewModelDaysType0] = {
    7,
    14,
    30,
}


def check_calendar_page_view_model_days_type_0(
    value: int,
) -> CalendarPageViewModelDaysType0:
    if value in CALENDAR_PAGE_VIEW_MODEL_DAYS_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CALENDAR_PAGE_VIEW_MODEL_DAYS_TYPE_0_VALUES!r}"
    )
