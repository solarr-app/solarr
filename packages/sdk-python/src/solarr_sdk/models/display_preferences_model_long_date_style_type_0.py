from typing import Literal

DisplayPreferencesModelLongDateStyleType0 = Literal["full", "long"]

DISPLAY_PREFERENCES_MODEL_LONG_DATE_STYLE_TYPE_0_VALUES: set[
    DisplayPreferencesModelLongDateStyleType0
] = {
    "full",
    "long",
}


def check_display_preferences_model_long_date_style_type_0(
    value: str,
) -> DisplayPreferencesModelLongDateStyleType0:
    if value in DISPLAY_PREFERENCES_MODEL_LONG_DATE_STYLE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {DISPLAY_PREFERENCES_MODEL_LONG_DATE_STYLE_TYPE_0_VALUES!r}"
    )
