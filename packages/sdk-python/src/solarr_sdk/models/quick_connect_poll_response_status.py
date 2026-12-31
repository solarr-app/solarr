from typing import Literal

QuickConnectPollResponseStatus = Literal["authenticated", "pending"]

QUICK_CONNECT_POLL_RESPONSE_STATUS_VALUES: set[QuickConnectPollResponseStatus] = {
    "authenticated",
    "pending",
}


def check_quick_connect_poll_response_status(
    value: str,
) -> QuickConnectPollResponseStatus:
    if value in QUICK_CONNECT_POLL_RESPONSE_STATUS_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {QUICK_CONNECT_POLL_RESPONSE_STATUS_VALUES!r}"
    )
