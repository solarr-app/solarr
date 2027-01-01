from typing import Literal

LibraryResolveResponseUnavailableReasonType0 = Literal[
    "ambiguous", "kind_off", "refused", "removing", "unbridged"
]

LIBRARY_RESOLVE_RESPONSE_UNAVAILABLE_REASON_TYPE_0_VALUES: set[
    LibraryResolveResponseUnavailableReasonType0
] = {
    "ambiguous",
    "kind_off",
    "refused",
    "removing",
    "unbridged",
}


def check_library_resolve_response_unavailable_reason_type_0(
    value: str,
) -> LibraryResolveResponseUnavailableReasonType0:
    if value in LIBRARY_RESOLVE_RESPONSE_UNAVAILABLE_REASON_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LIBRARY_RESOLVE_RESPONSE_UNAVAILABLE_REASON_TYPE_0_VALUES!r}"
    )
