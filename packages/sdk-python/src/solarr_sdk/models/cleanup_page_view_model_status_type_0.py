from typing import Literal

CleanupPageViewModelStatusType0 = Literal[
    "all",
    "ambiguous",
    "candidate",
    "excluded",
    "protected",
    "stale",
    "unavailable",
    "unknown",
    "unmatched",
    "watched",
    "young",
]

CLEANUP_PAGE_VIEW_MODEL_STATUS_TYPE_0_VALUES: set[CleanupPageViewModelStatusType0] = {
    "all",
    "ambiguous",
    "candidate",
    "excluded",
    "protected",
    "stale",
    "unavailable",
    "unknown",
    "unmatched",
    "watched",
    "young",
}


def check_cleanup_page_view_model_status_type_0(
    value: str,
) -> CleanupPageViewModelStatusType0:
    if value in CLEANUP_PAGE_VIEW_MODEL_STATUS_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {CLEANUP_PAGE_VIEW_MODEL_STATUS_TYPE_0_VALUES!r}"
    )
