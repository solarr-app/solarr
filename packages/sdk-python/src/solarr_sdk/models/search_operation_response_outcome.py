from typing import Literal

SearchOperationResponseOutcome = Literal[
    "cancelled",
    "download_already_started",
    "failed",
    "interrupted",
    "no_result",
    "pending",
    "reused",
    "started",
    "timeout",
    "uncertain",
]

SEARCH_OPERATION_RESPONSE_OUTCOME_VALUES: set[SearchOperationResponseOutcome] = {
    "cancelled",
    "download_already_started",
    "failed",
    "interrupted",
    "no_result",
    "pending",
    "reused",
    "started",
    "timeout",
    "uncertain",
}


def check_search_operation_response_outcome(
    value: str,
) -> SearchOperationResponseOutcome:
    if value in SEARCH_OPERATION_RESPONSE_OUTCOME_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {SEARCH_OPERATION_RESPONSE_OUTCOME_VALUES!r}"
    )
