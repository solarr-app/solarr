from typing import Literal

SessionResponsePrincipalType0 = Literal["api_key", "user"]

SESSION_RESPONSE_PRINCIPAL_TYPE_0_VALUES: set[SessionResponsePrincipalType0] = {
    "api_key",
    "user",
}


def check_session_response_principal_type_0(
    value: str,
) -> SessionResponsePrincipalType0:
    if value in SESSION_RESPONSE_PRINCIPAL_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {SESSION_RESPONSE_PRINCIPAL_TYPE_0_VALUES!r}"
    )
