from typing import Literal

DiskLocationResponseKind = Literal["data-directory", "root-folder"]

DISK_LOCATION_RESPONSE_KIND_VALUES: set[DiskLocationResponseKind] = {
    "data-directory",
    "root-folder",
}


def check_disk_location_response_kind(value: str) -> DiskLocationResponseKind:
    if value in DISK_LOCATION_RESPONSE_KIND_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {DISK_LOCATION_RESPONSE_KIND_VALUES!r}"
    )
