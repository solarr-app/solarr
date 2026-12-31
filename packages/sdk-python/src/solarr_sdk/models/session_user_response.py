from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.session_user_response_auth_source import (
    SessionUserResponseAuthSource,
    check_session_user_response_auth_source,
)
from ..models.session_user_response_role import (
    SessionUserResponseRole,
    check_session_user_response_role,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="SessionUserResponse")


@_attrs_define
class SessionUserResponse:
    """
    Attributes:
        id (int):
        role (SessionUserResponseRole):
        username (str):
        auth_server_name (None | str | Unset):
        auth_source (SessionUserResponseAuthSource | Unset):  Default: 'local'.
    """

    id: int
    role: SessionUserResponseRole
    username: str
    auth_server_name: None | str | Unset = UNSET
    auth_source: SessionUserResponseAuthSource | Unset = "local"
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        role: str = self.role

        username = self.username

        auth_server_name: None | str | Unset
        if isinstance(self.auth_server_name, Unset):
            auth_server_name = UNSET
        else:
            auth_server_name = self.auth_server_name

        auth_source: str | Unset = UNSET
        if not isinstance(self.auth_source, Unset):
            auth_source = self.auth_source

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "role": role,
                "username": username,
            }
        )
        if auth_server_name is not UNSET:
            field_dict["auth_server_name"] = auth_server_name
        if auth_source is not UNSET:
            field_dict["auth_source"] = auth_source

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        role = check_session_user_response_role(d.pop("role"))

        username = d.pop("username")

        def _parse_auth_server_name(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        auth_server_name = _parse_auth_server_name(d.pop("auth_server_name", UNSET))

        _auth_source = d.pop("auth_source", UNSET)
        auth_source: SessionUserResponseAuthSource | Unset
        if isinstance(_auth_source, Unset):
            auth_source = UNSET
        else:
            auth_source = check_session_user_response_auth_source(_auth_source)

        session_user_response = cls(
            id=id,
            role=role,
            username=username,
            auth_server_name=auth_server_name,
            auth_source=auth_source,
        )

        session_user_response.additional_properties = d
        return session_user_response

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
