from typing import Literal

FileOrganizationOperationResponseState = Literal[
    "completed", "interrupted", "partial", "previewed", "queued", "running"
]

FILE_ORGANIZATION_OPERATION_RESPONSE_STATE_VALUES: set[
    FileOrganizationOperationResponseState
] = {
    "completed",
    "interrupted",
    "partial",
    "previewed",
    "queued",
    "running",
}


def check_file_organization_operation_response_state(
    value: str,
) -> FileOrganizationOperationResponseState:
    if value in FILE_ORGANIZATION_OPERATION_RESPONSE_STATE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {FILE_ORGANIZATION_OPERATION_RESPONSE_STATE_VALUES!r}"
    )
