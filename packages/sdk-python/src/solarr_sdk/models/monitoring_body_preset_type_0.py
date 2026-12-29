from typing import Literal

MonitoringBodyPresetType0 = Literal["all", "future", "missing", "none"]

MONITORING_BODY_PRESET_TYPE_0_VALUES: set[MonitoringBodyPresetType0] = {
    "all",
    "future",
    "missing",
    "none",
}


def check_monitoring_body_preset_type_0(value: str) -> MonitoringBodyPresetType0:
    if value in MONITORING_BODY_PRESET_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {MONITORING_BODY_PRESET_TYPE_0_VALUES!r}"
    )
