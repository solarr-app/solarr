from typing import Literal

SessionUserResponseRole = Literal["admin", "editor", "viewer"]

SESSION_USER_RESPONSE_ROLE_VALUES: set[SessionUserResponseRole] = {
    "admin",
    "editor",
    "viewer",
}


def check_session_user_response_role(value: str) -> SessionUserResponseRole:
    if value in SESSION_USER_RESPONSE_ROLE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {SESSION_USER_RESPONSE_ROLE_VALUES!r}"
    )
