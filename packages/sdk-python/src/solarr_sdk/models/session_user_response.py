from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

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
    """

    id: int
    role: SessionUserResponseRole
    username: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        role: str = self.role

        username = self.username

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "role": role,
                "username": username,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        role = check_session_user_response_role(d.pop("role"))

        username = d.pop("username")

        session_user_response = cls(
            id=id,
            role=role,
            username=username,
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
