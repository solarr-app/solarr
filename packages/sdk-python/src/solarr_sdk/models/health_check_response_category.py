from typing import Literal

HealthCheckResponseCategory = Literal["host", "provider", "storage"]

HEALTH_CHECK_RESPONSE_CATEGORY_VALUES: set[HealthCheckResponseCategory] = {
    "host",
    "provider",
    "storage",
}


def check_health_check_response_category(value: str) -> HealthCheckResponseCategory:
    if value in HEALTH_CHECK_RESPONSE_CATEGORY_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {HEALTH_CHECK_RESPONSE_CATEGORY_VALUES!r}"
    )
