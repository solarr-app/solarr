from typing import Literal

ImportUsersBodyRoleType0 = Literal["editor", "requester", "viewer"]

IMPORT_USERS_BODY_ROLE_TYPE_0_VALUES: set[ImportUsersBodyRoleType0] = {
    "editor",
    "requester",
    "viewer",
}


def check_import_users_body_role_type_0(value: str) -> ImportUsersBodyRoleType0:
    if value in IMPORT_USERS_BODY_ROLE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {IMPORT_USERS_BODY_ROLE_TYPE_0_VALUES!r}"
    )
