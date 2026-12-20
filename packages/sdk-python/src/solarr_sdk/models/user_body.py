from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.user_body_role import UserBodyRole, check_user_body_role
from ..types import UNSET, Unset

T = TypeVar("T", bound="UserBody")


@_attrs_define
class UserBody:
    """``setup_code`` is the one-time code from the log that a caller without
    a credential needs to create the first administrator (ADR-0066).

        Attributes:
            password (str):
            role (UserBodyRole):
            username (str):
            setup_code (None | str | Unset):
    """

    password: str
    role: UserBodyRole
    username: str
    setup_code: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        password = self.password

        role: str = self.role

        username = self.username

        setup_code: None | str | Unset
        if isinstance(self.setup_code, Unset):
            setup_code = UNSET
        else:
            setup_code = self.setup_code

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "password": password,
                "role": role,
                "username": username,
            }
        )
        if setup_code is not UNSET:
            field_dict["setup_code"] = setup_code

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        password = d.pop("password")

        role = check_user_body_role(d.pop("role"))

        username = d.pop("username")

        def _parse_setup_code(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        setup_code = _parse_setup_code(d.pop("setup_code", UNSET))

        user_body = cls(
            password=password,
            role=role,
            username=username,
            setup_code=setup_code,
        )

        user_body.additional_properties = d
        return user_body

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
