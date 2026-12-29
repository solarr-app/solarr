from typing import Literal

MonitoringActionResponsePreset = Literal["all", "future", "missing", "none"]

MONITORING_ACTION_RESPONSE_PRESET_VALUES: set[MonitoringActionResponsePreset] = {
    "all",
    "future",
    "missing",
    "none",
}


def check_monitoring_action_response_preset(
    value: str,
) -> MonitoringActionResponsePreset:
    if value in MONITORING_ACTION_RESPONSE_PRESET_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {MONITORING_ACTION_RESPONSE_PRESET_VALUES!r}"
    )
