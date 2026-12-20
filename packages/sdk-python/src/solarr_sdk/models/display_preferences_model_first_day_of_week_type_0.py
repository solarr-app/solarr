from typing import Literal

DisplayPreferencesModelFirstDayOfWeekType0 = Literal[1, 2, 3, 4, 5, 6, 7]

DISPLAY_PREFERENCES_MODEL_FIRST_DAY_OF_WEEK_TYPE_0_VALUES: set[
    DisplayPreferencesModelFirstDayOfWeekType0
] = {
    1,
    2,
    3,
    4,
    5,
    6,
    7,
}


def check_display_preferences_model_first_day_of_week_type_0(
    value: int,
) -> DisplayPreferencesModelFirstDayOfWeekType0:
    if value in DISPLAY_PREFERENCES_MODEL_FIRST_DAY_OF_WEEK_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {DISPLAY_PREFERENCES_MODEL_FIRST_DAY_OF_WEEK_TYPE_0_VALUES!r}"
    )
