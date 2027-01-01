from typing import Literal

SessionResponsePermissionsItem = Literal[
    "discover.browse",
    "library.manage",
    "library.read",
    "requests.own",
    "requests.view",
    "settings.manage",
    "users.manage",
]

SESSION_RESPONSE_PERMISSIONS_ITEM_VALUES: set[SessionResponsePermissionsItem] = {
    "discover.browse",
    "library.manage",
    "library.read",
    "requests.own",
    "requests.view",
    "settings.manage",
    "users.manage",
}


def check_session_response_permissions_item(
    value: str,
) -> SessionResponsePermissionsItem:
    if value in SESSION_RESPONSE_PERMISSIONS_ITEM_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {SESSION_RESPONSE_PERMISSIONS_ITEM_VALUES!r}"
    )
