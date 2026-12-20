from typing import Literal

SearchOperationResponsePhase = Literal[
    "cancelled",
    "dispatching",
    "failed",
    "finished",
    "finishing",
    "interrupted",
    "queued",
    "searching",
    "timed_out",
    "uncertain",
]

SEARCH_OPERATION_RESPONSE_PHASE_VALUES: set[SearchOperationResponsePhase] = {
    "cancelled",
    "dispatching",
    "failed",
    "finished",
    "finishing",
    "interrupted",
    "queued",
    "searching",
    "timed_out",
    "uncertain",
}


def check_search_operation_response_phase(value: str) -> SearchOperationResponsePhase:
    if value in SEARCH_OPERATION_RESPONSE_PHASE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {SEARCH_OPERATION_RESPONSE_PHASE_VALUES!r}"
    )
