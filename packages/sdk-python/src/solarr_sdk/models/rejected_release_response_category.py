from typing import Literal

RejectedReleaseResponseCategory = Literal[
    "blocklisted",
    "downloading",
    "format_score",
    "language",
    "mismatch",
    "not_upgrade",
    "other",
    "quality",
    "seeders",
    "size",
]

REJECTED_RELEASE_RESPONSE_CATEGORY_VALUES: set[RejectedReleaseResponseCategory] = {
    "blocklisted",
    "downloading",
    "format_score",
    "language",
    "mismatch",
    "not_upgrade",
    "other",
    "quality",
    "seeders",
    "size",
}


def check_rejected_release_response_category(
    value: str,
) -> RejectedReleaseResponseCategory:
    if value in REJECTED_RELEASE_RESPONSE_CATEGORY_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {REJECTED_RELEASE_RESPONSE_CATEGORY_VALUES!r}"
    )
