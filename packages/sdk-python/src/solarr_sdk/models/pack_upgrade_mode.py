from typing import Literal

PackUpgradeMode = Literal["all", "any", "threshold"]

PACK_UPGRADE_MODE_VALUES: set[PackUpgradeMode] = {
    "all",
    "any",
    "threshold",
}


def check_pack_upgrade_mode(value: str) -> PackUpgradeMode:
    if value in PACK_UPGRADE_MODE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {PACK_UPGRADE_MODE_VALUES!r}"
    )
