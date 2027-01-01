from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.session_response_permissions_item import (
    SessionResponsePermissionsItem,
    check_session_response_permissions_item,
)
from ..models.session_response_principal_type_0 import (
    SessionResponsePrincipalType0,
    check_session_response_principal_type_0,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.external_sign_in_option_response import ExternalSignInOptionResponse
    from ..models.interface_preferences_response import InterfacePreferencesResponse
    from ..models.session_user_response import SessionUserResponse


T = TypeVar("T", bound="SessionResponse")


@_attrs_define
class SessionResponse:
    """Who this caller is to the host; answered to signed-out callers too.

    ``setup_required`` is true while the host has no account, which is what
    sends every page to creating the first administrator (ADR-0066).
    ``preferences`` is the signed-in account's own document, answered with the
    session so the first page drawn already knows the reader's defaults; null
    for any principal that is not an account.

        Attributes:
            authenticated (bool):
            permissions (list[SessionResponsePermissionsItem]):
            preferences (InterfacePreferencesResponse | None):
            principal (None | SessionResponsePrincipalType0):
            requests_enabled (bool):
            setup_complete (bool):
            setup_required (bool):
            shows_requests (bool):
            user (None | SessionUserResponse):
            external_sign_in (list[ExternalSignInOptionResponse] | Unset):
    """

    authenticated: bool
    permissions: list[SessionResponsePermissionsItem]
    preferences: InterfacePreferencesResponse | None
    principal: None | SessionResponsePrincipalType0
    requests_enabled: bool
    setup_complete: bool
    setup_required: bool
    shows_requests: bool
    user: None | SessionUserResponse
    external_sign_in: list[ExternalSignInOptionResponse] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.external_sign_in_option_response import (
            ExternalSignInOptionResponse,  # noqa: PLC0415
        )
        from ..models.interface_preferences_response import InterfacePreferencesResponse  # noqa: PLC0415
        from ..models.session_user_response import SessionUserResponse  # noqa: PLC0415

        authenticated = self.authenticated

        permissions = []
        for permissions_item_data in self.permissions:
            permissions_item: str = permissions_item_data
            permissions.append(permissions_item)

        preferences: dict[str, Any] | None
        if isinstance(self.preferences, InterfacePreferencesResponse):
            preferences = self.preferences.to_dict()
        else:
            preferences = self.preferences

        principal: None | str
        if isinstance(self.principal, str):
            principal = self.principal
        else:
            principal = self.principal

        requests_enabled = self.requests_enabled

        setup_complete = self.setup_complete

        setup_required = self.setup_required

        shows_requests = self.shows_requests

        user: dict[str, Any] | None
        if isinstance(self.user, SessionUserResponse):
            user = self.user.to_dict()
        else:
            user = self.user

        external_sign_in: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.external_sign_in, Unset):
            external_sign_in = []
            for external_sign_in_item_data in self.external_sign_in:
                external_sign_in_item = external_sign_in_item_data.to_dict()
                external_sign_in.append(external_sign_in_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "authenticated": authenticated,
                "permissions": permissions,
                "preferences": preferences,
                "principal": principal,
                "requests_enabled": requests_enabled,
                "setup_complete": setup_complete,
                "setup_required": setup_required,
                "shows_requests": shows_requests,
                "user": user,
            }
        )
        if external_sign_in is not UNSET:
            field_dict["external_sign_in"] = external_sign_in

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.external_sign_in_option_response import (
            ExternalSignInOptionResponse,  # noqa: PLC0415
        )
        from ..models.interface_preferences_response import InterfacePreferencesResponse  # noqa: PLC0415
        from ..models.session_user_response import SessionUserResponse  # noqa: PLC0415

        d = dict(src_dict)
        authenticated = d.pop("authenticated")

        permissions = []
        _permissions = d.pop("permissions")
        for permissions_item_data in _permissions:
            permissions_item = check_session_response_permissions_item(
                permissions_item_data
            )

            permissions.append(permissions_item)

        def _parse_preferences(data: object) -> InterfacePreferencesResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                preferences_type_0 = InterfacePreferencesResponse.from_dict(data)

                return preferences_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(InterfacePreferencesResponse | None, data)

        preferences = _parse_preferences(d.pop("preferences"))

        def _parse_principal(data: object) -> None | SessionResponsePrincipalType0:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                principal_type_0 = check_session_response_principal_type_0(data)

                return principal_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | SessionResponsePrincipalType0, data)

        principal = _parse_principal(d.pop("principal"))

        requests_enabled = d.pop("requests_enabled")

        setup_complete = d.pop("setup_complete")

        setup_required = d.pop("setup_required")

        shows_requests = d.pop("shows_requests")

        def _parse_user(data: object) -> None | SessionUserResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                user_type_0 = SessionUserResponse.from_dict(data)

                return user_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | SessionUserResponse, data)

        user = _parse_user(d.pop("user"))

        _external_sign_in = d.pop("external_sign_in", UNSET)
        external_sign_in: list[ExternalSignInOptionResponse] | Unset = UNSET
        if _external_sign_in is not UNSET:
            external_sign_in = []
            for external_sign_in_item_data in _external_sign_in:
                external_sign_in_item = ExternalSignInOptionResponse.from_dict(
                    external_sign_in_item_data
                )

                external_sign_in.append(external_sign_in_item)

        session_response = cls(
            authenticated=authenticated,
            permissions=permissions,
            preferences=preferences,
            principal=principal,
            requests_enabled=requests_enabled,
            setup_complete=setup_complete,
            setup_required=setup_required,
            shows_requests=shows_requests,
            user=user,
            external_sign_in=external_sign_in,
        )

        session_response.additional_properties = d
        return session_response

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
