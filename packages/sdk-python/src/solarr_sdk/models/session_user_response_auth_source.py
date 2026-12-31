from typing import Literal

SessionUserResponseAuthSource = Literal["external", "local"]

SESSION_USER_RESPONSE_AUTH_SOURCE_VALUES: set[SessionUserResponseAuthSource] = {
    "external",
    "local",
}


def check_session_user_response_auth_source(
    value: str,
) -> SessionUserResponseAuthSource:
    if value in SESSION_USER_RESPONSE_AUTH_SOURCE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {SESSION_USER_RESPONSE_AUTH_SOURCE_VALUES!r}"
    )
