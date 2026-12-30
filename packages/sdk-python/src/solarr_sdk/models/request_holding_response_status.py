from typing import Literal

RequestHoldingResponseStatus = Literal["available", "partly_available"]

REQUEST_HOLDING_RESPONSE_STATUS_VALUES: set[RequestHoldingResponseStatus] = {
    "available",
    "partly_available",
}


def check_request_holding_response_status(value: str) -> RequestHoldingResponseStatus:
    if value in REQUEST_HOLDING_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {REQUEST_HOLDING_RESPONSE_STATUS_VALUES!r}"
    )
