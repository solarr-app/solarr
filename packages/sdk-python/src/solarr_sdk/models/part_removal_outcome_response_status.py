from typing import Literal

PartRemovalOutcomeResponseStatus = Literal[
    "already_missing", "deleted", "failed", "preserved"
]

PART_REMOVAL_OUTCOME_RESPONSE_STATUS_VALUES: set[PartRemovalOutcomeResponseStatus] = {
    "already_missing",
    "deleted",
    "failed",
    "preserved",
}


def check_part_removal_outcome_response_status(
    value: str,
) -> PartRemovalOutcomeResponseStatus:
    if value in PART_REMOVAL_OUTCOME_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {PART_REMOVAL_OUTCOME_RESPONSE_STATUS_VALUES!r}"
    )
