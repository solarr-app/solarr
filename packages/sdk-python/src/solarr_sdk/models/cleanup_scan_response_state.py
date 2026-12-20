from typing import Literal

CleanupScanResponseState = Literal[
    "completed", "failed", "interrupted", "queued", "running"
]

CLEANUP_SCAN_RESPONSE_STATE_VALUES: set[CleanupScanResponseState] = {
    "completed",
    "failed",
    "interrupted",
    "queued",
    "running",
}


def check_cleanup_scan_response_state(value: str) -> CleanupScanResponseState:
    if value in CLEANUP_SCAN_RESPONSE_STATE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CLEANUP_SCAN_RESPONSE_STATE_VALUES!r}"
    )
