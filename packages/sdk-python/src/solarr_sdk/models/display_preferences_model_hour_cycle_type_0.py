from typing import Literal

DisplayPreferencesModelHourCycleType0 = Literal["h12", "h23"]

DISPLAY_PREFERENCES_MODEL_HOUR_CYCLE_TYPE_0_VALUES: set[
    DisplayPreferencesModelHourCycleType0
] = {
    "h12",
    "h23",
}


def check_display_preferences_model_hour_cycle_type_0(
    value: str,
) -> DisplayPreferencesModelHourCycleType0:
    if value in DISPLAY_PREFERENCES_MODEL_HOUR_CYCLE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {DISPLAY_PREFERENCES_MODEL_HOUR_CYCLE_TYPE_0_VALUES!r}"
    )
