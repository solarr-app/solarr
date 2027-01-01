from typing import Literal

ShellPreferencesModelStartPageType0 = Literal[
    "calendar", "discover", "library", "queue", "wanted"
]

SHELL_PREFERENCES_MODEL_START_PAGE_TYPE_0_VALUES: set[
    ShellPreferencesModelStartPageType0
] = {
    "calendar",
    "discover",
    "library",
    "queue",
    "wanted",
}


def check_shell_preferences_model_start_page_type_0(
    value: str,
) -> ShellPreferencesModelStartPageType0:
    if value in SHELL_PREFERENCES_MODEL_START_PAGE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {SHELL_PREFERENCES_MODEL_START_PAGE_TYPE_0_VALUES!r}"
    )
