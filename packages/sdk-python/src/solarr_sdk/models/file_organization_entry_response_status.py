from typing import Literal

FileOrganizationEntryResponseStatus = Literal[
    "blocked", "failed", "moved", "ready", "unchanged"
]

FILE_ORGANIZATION_ENTRY_RESPONSE_STATUS_VALUES: set[
    FileOrganizationEntryResponseStatus
] = {
    "blocked",
    "failed",
    "moved",
    "ready",
    "unchanged",
}


def check_file_organization_entry_response_status(
    value: str,
) -> FileOrganizationEntryResponseStatus:
    if value in FILE_ORGANIZATION_ENTRY_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {FILE_ORGANIZATION_ENTRY_RESPONSE_STATUS_VALUES!r}"
    )
