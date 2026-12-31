from typing import Literal

UserResponseAuthSource = Literal["external", "local"]

USER_RESPONSE_AUTH_SOURCE_VALUES: set[UserResponseAuthSource] = {
    "external",
    "local",
}


def check_user_response_auth_source(value: str) -> UserResponseAuthSource:
    if value in USER_RESPONSE_AUTH_SOURCE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {USER_RESPONSE_AUTH_SOURCE_VALUES!r}"
    )
