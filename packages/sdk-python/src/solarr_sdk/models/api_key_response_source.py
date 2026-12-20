from typing import Literal

ApiKeyResponseSource = Literal["environment", "generated"]

API_KEY_RESPONSE_SOURCE_VALUES: set[ApiKeyResponseSource] = {
    "environment",
    "generated",
}


def check_api_key_response_source(value: str) -> ApiKeyResponseSource:
    if value in API_KEY_RESPONSE_SOURCE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {API_KEY_RESPONSE_SOURCE_VALUES!r}"
    )
