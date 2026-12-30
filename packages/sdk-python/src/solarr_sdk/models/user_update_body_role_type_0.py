from typing import Literal

UserUpdateBodyRoleType0 = Literal["admin", "editor", "requester", "viewer"]

USER_UPDATE_BODY_ROLE_TYPE_0_VALUES: set[UserUpdateBodyRoleType0] = {
    "admin",
    "editor",
    "requester",
    "viewer",
}


def check_user_update_body_role_type_0(value: str) -> UserUpdateBodyRoleType0:
    if value in USER_UPDATE_BODY_ROLE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {USER_UPDATE_BODY_ROLE_TYPE_0_VALUES!r}"
    )
