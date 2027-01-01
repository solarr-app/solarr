from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.user_response_auth_source import (
    UserResponseAuthSource,
    check_user_response_auth_source,
)
from ..models.user_response_role import UserResponseRole, check_user_response_role
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_allowance_response import RequestAllowanceResponse


T = TypeVar("T", bound="UserResponse")


@_attrs_define
class UserResponse:
    """
    Attributes:
        created_at (datetime.datetime):
        id (int):
        requests (list[RequestAllowanceResponse] | None):
        role (UserResponseRole):
        updated_at (datetime.datetime):
        username (str):
        auth_server_available (bool | None | Unset):
        auth_server_key (None | str | Unset):
        auth_server_name (None | str | Unset):
        auth_source (UserResponseAuthSource | Unset):  Default: 'local'.
        external_user_id (None | str | Unset):
        uses_default_requests (bool | None | Unset):
    """

    created_at: datetime.datetime
    id: int
    requests: list[RequestAllowanceResponse] | None
    role: UserResponseRole
    updated_at: datetime.datetime
    username: str
    auth_server_available: bool | None | Unset = UNSET
    auth_server_key: None | str | Unset = UNSET
    auth_server_name: None | str | Unset = UNSET
    auth_source: UserResponseAuthSource | Unset = "local"
    external_user_id: None | str | Unset = UNSET
    uses_default_requests: bool | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_allowance_response import RequestAllowanceResponse  # noqa: PLC0415

        created_at = self.created_at.isoformat()

        id = self.id

        requests: list[dict[str, Any]] | None
        if isinstance(self.requests, list):
            requests = []
            for requests_type_0_item_data in self.requests:
                requests_type_0_item = requests_type_0_item_data.to_dict()
                requests.append(requests_type_0_item)

        else:
            requests = self.requests

        role: str = self.role

        updated_at = self.updated_at.isoformat()

        username = self.username

        auth_server_available: bool | None | Unset
        if isinstance(self.auth_server_available, Unset):
            auth_server_available = UNSET
        else:
            auth_server_available = self.auth_server_available

        auth_server_key: None | str | Unset
        if isinstance(self.auth_server_key, Unset):
            auth_server_key = UNSET
        else:
            auth_server_key = self.auth_server_key

        auth_server_name: None | str | Unset
        if isinstance(self.auth_server_name, Unset):
            auth_server_name = UNSET
        else:
            auth_server_name = self.auth_server_name

        auth_source: str | Unset = UNSET
        if not isinstance(self.auth_source, Unset):
            auth_source = self.auth_source

        external_user_id: None | str | Unset
        if isinstance(self.external_user_id, Unset):
            external_user_id = UNSET
        else:
            external_user_id = self.external_user_id

        uses_default_requests: bool | None | Unset
        if isinstance(self.uses_default_requests, Unset):
            uses_default_requests = UNSET
        else:
            uses_default_requests = self.uses_default_requests

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "created_at": created_at,
                "id": id,
                "requests": requests,
                "role": role,
                "updated_at": updated_at,
                "username": username,
            }
        )
        if auth_server_available is not UNSET:
            field_dict["auth_server_available"] = auth_server_available
        if auth_server_key is not UNSET:
            field_dict["auth_server_key"] = auth_server_key
        if auth_server_name is not UNSET:
            field_dict["auth_server_name"] = auth_server_name
        if auth_source is not UNSET:
            field_dict["auth_source"] = auth_source
        if external_user_id is not UNSET:
            field_dict["external_user_id"] = external_user_id
        if uses_default_requests is not UNSET:
            field_dict["uses_default_requests"] = uses_default_requests

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_allowance_response import RequestAllowanceResponse  # noqa: PLC0415

        d = dict(src_dict)
        created_at = datetime.datetime.fromisoformat(d.pop("created_at"))

        id = d.pop("id")

        def _parse_requests(data: object) -> list[RequestAllowanceResponse] | None:
            if data is None:
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                requests_type_0 = []
                _requests_type_0 = data
                for requests_type_0_item_data in _requests_type_0:
                    requests_type_0_item = RequestAllowanceResponse.from_dict(
                        requests_type_0_item_data
                    )

                    requests_type_0.append(requests_type_0_item)

                return requests_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[RequestAllowanceResponse] | None, data)

        requests = _parse_requests(d.pop("requests"))

        role = check_user_response_role(d.pop("role"))

        updated_at = datetime.datetime.fromisoformat(d.pop("updated_at"))

        username = d.pop("username")

        def _parse_auth_server_available(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        auth_server_available = _parse_auth_server_available(
            d.pop("auth_server_available", UNSET)
        )

        def _parse_auth_server_key(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        auth_server_key = _parse_auth_server_key(d.pop("auth_server_key", UNSET))

        def _parse_auth_server_name(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        auth_server_name = _parse_auth_server_name(d.pop("auth_server_name", UNSET))

        _auth_source = d.pop("auth_source", UNSET)
        auth_source: UserResponseAuthSource | Unset
        if isinstance(_auth_source, Unset):
            auth_source = UNSET
        else:
            auth_source = check_user_response_auth_source(_auth_source)

        def _parse_external_user_id(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        external_user_id = _parse_external_user_id(d.pop("external_user_id", UNSET))

        def _parse_uses_default_requests(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        uses_default_requests = _parse_uses_default_requests(
            d.pop("uses_default_requests", UNSET)
        )

        user_response = cls(
            created_at=created_at,
            id=id,
            requests=requests,
            role=role,
            updated_at=updated_at,
            username=username,
            auth_server_available=auth_server_available,
            auth_server_key=auth_server_key,
            auth_server_name=auth_server_name,
            auth_source=auth_source,
            external_user_id=external_user_id,
            uses_default_requests=uses_default_requests,
        )

        user_response.additional_properties = d
        return user_response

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
