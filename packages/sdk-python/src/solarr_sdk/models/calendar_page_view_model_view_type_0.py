from typing import Literal

CalendarPageViewModelViewType0 = Literal["agenda", "month", "week"]

CALENDAR_PAGE_VIEW_MODEL_VIEW_TYPE_0_VALUES: set[CalendarPageViewModelViewType0] = {
    "agenda",
    "month",
    "week",
}


def check_calendar_page_view_model_view_type_0(
    value: str,
) -> CalendarPageViewModelViewType0:
    if value in CALENDAR_PAGE_VIEW_MODEL_VIEW_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CALENDAR_PAGE_VIEW_MODEL_VIEW_TYPE_0_VALUES!r}"
    )
