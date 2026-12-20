from typing import Literal

ManualImportFileResponseMatch = Literal["ambiguous", "matched", "unmatched"]

MANUAL_IMPORT_FILE_RESPONSE_MATCH_VALUES: set[ManualImportFileResponseMatch] = {
    "ambiguous",
    "matched",
    "unmatched",
}


def check_manual_import_file_response_match(
    value: str,
) -> ManualImportFileResponseMatch:
    if value in MANUAL_IMPORT_FILE_RESPONSE_MATCH_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {MANUAL_IMPORT_FILE_RESPONSE_MATCH_VALUES!r}"
    )
