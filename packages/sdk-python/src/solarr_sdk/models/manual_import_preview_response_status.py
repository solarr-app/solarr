from typing import Literal

ManualImportPreviewResponseStatus = Literal["already_imported", "blocked", "ready"]

MANUAL_IMPORT_PREVIEW_RESPONSE_STATUS_VALUES: set[ManualImportPreviewResponseStatus] = {
    "already_imported",
    "blocked",
    "ready",
}


def check_manual_import_preview_response_status(
    value: str,
) -> ManualImportPreviewResponseStatus:
    if value in MANUAL_IMPORT_PREVIEW_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {MANUAL_IMPORT_PREVIEW_RESPONSE_STATUS_VALUES!r}"
    )
