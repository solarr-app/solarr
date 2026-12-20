from typing import Literal

LogSettingsResponseLevel = Literal["debug", "info"]

LOG_SETTINGS_RESPONSE_LEVEL_VALUES: set[LogSettingsResponseLevel] = {
    "debug",
    "info",
}


def check_log_settings_response_level(value: str) -> LogSettingsResponseLevel:
    if value in LOG_SETTINGS_RESPONSE_LEVEL_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LOG_SETTINGS_RESPONSE_LEVEL_VALUES!r}"
    )
