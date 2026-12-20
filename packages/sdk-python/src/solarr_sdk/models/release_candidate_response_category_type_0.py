from typing import Literal

ReleaseCandidateResponseCategoryType0 = Literal[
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

RELEASE_CANDIDATE_RESPONSE_CATEGORY_TYPE_0_VALUES: set[
    ReleaseCandidateResponseCategoryType0
] = {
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


def check_release_candidate_response_category_type_0(
    value: str,
) -> ReleaseCandidateResponseCategoryType0:
    if value in RELEASE_CANDIDATE_RESPONSE_CATEGORY_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {RELEASE_CANDIDATE_RESPONSE_CATEGORY_TYPE_0_VALUES!r}"
    )
