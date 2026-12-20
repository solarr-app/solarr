from typing import Literal

ManualImportResultResponseStatus = Literal["already_imported", "failed", "imported"]

MANUAL_IMPORT_RESULT_RESPONSE_STATUS_VALUES: set[ManualImportResultResponseStatus] = {
    "already_imported",
    "failed",
    "imported",
}


def check_manual_import_result_response_status(
    value: str,
) -> ManualImportResultResponseStatus:
    if value in MANUAL_IMPORT_RESULT_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {MANUAL_IMPORT_RESULT_RESPONSE_STATUS_VALUES!r}"
    )
