from typing import Literal

DisplayPreferencesModelDateStyleType0 = Literal["long", "medium", "short"]

DISPLAY_PREFERENCES_MODEL_DATE_STYLE_TYPE_0_VALUES: set[
    DisplayPreferencesModelDateStyleType0
] = {
    "long",
    "medium",
    "short",
}


def check_display_preferences_model_date_style_type_0(
    value: str,
) -> DisplayPreferencesModelDateStyleType0:
    if value in DISPLAY_PREFERENCES_MODEL_DATE_STYLE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {DISPLAY_PREFERENCES_MODEL_DATE_STYLE_TYPE_0_VALUES!r}"
    )
