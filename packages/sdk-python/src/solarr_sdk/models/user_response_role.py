from typing import Literal

UserResponseRole = Literal["admin", "editor", "requester", "viewer"]

USER_RESPONSE_ROLE_VALUES: set[UserResponseRole] = {
    "admin",
    "editor",
    "requester",
    "viewer",
}


def check_user_response_role(value: str) -> UserResponseRole:
    if value in USER_RESPONSE_ROLE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {USER_RESPONSE_ROLE_VALUES!r}"
    )
