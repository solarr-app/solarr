from typing import Literal

MinimumAvailability = Literal["announced", "in_cinemas", "released"]

MINIMUM_AVAILABILITY_VALUES: set[MinimumAvailability] = {
    "announced",
    "in_cinemas",
    "released",
}


def check_minimum_availability(value: str) -> MinimumAvailability:
    if value in MINIMUM_AVAILABILITY_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {MINIMUM_AVAILABILITY_VALUES!r}"
    )
