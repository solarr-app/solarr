from typing import Literal

UpdateReportResponseStatus = Literal["available", "current", "off", "unknown"]

UPDATE_REPORT_RESPONSE_STATUS_VALUES: set[UpdateReportResponseStatus] = {
    "available",
    "current",
    "off",
    "unknown",
}


def check_update_report_response_status(value: str) -> UpdateReportResponseStatus:
    if value in UPDATE_REPORT_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {UPDATE_REPORT_RESPONSE_STATUS_VALUES!r}"
    )
