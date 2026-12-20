from typing import Literal

NamingFieldResponseRole = Literal["choice", "file", "folder"]

NAMING_FIELD_RESPONSE_ROLE_VALUES: set[NamingFieldResponseRole] = {
    "choice",
    "file",
    "folder",
}


def check_naming_field_response_role(value: str) -> NamingFieldResponseRole:
    if value in NAMING_FIELD_RESPONSE_ROLE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {NAMING_FIELD_RESPONSE_ROLE_VALUES!r}"
    )
