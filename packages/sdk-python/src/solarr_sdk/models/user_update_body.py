from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.user_update_body_role_type_0 import (
    UserUpdateBodyRoleType0,
    check_user_update_body_role_type_0,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_allowance_body import RequestAllowanceBody


T = TypeVar("T", bound="UserUpdateBody")


@_attrs_define
class UserUpdateBody:
    """An omitted field keeps its value.

    Attributes:
        password (None | str | Unset):
        requests (list[RequestAllowanceBody] | None | Unset):
        role (None | Unset | UserUpdateBodyRoleType0):
    """

    password: None | str | Unset = UNSET
    requests: list[RequestAllowanceBody] | None | Unset = UNSET
    role: None | Unset | UserUpdateBodyRoleType0 = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_allowance_body import RequestAllowanceBody  # noqa: PLC0415

        password: None | str | Unset
        if isinstance(self.password, Unset):
            password = UNSET
        else:
            password = self.password

        requests: list[dict[str, Any]] | None | Unset
        if isinstance(self.requests, Unset):
            requests = UNSET
        elif isinstance(self.requests, list):
            requests = []
            for requests_type_0_item_data in self.requests:
                requests_type_0_item = requests_type_0_item_data.to_dict()
                requests.append(requests_type_0_item)

        else:
            requests = self.requests

        role: None | str | Unset
        if isinstance(self.role, Unset):
            role = UNSET
        elif isinstance(self.role, str):
            role = self.role
        else:
            role = self.role

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if password is not UNSET:
            field_dict["password"] = password
        if requests is not UNSET:
            field_dict["requests"] = requests
        if role is not UNSET:
            field_dict["role"] = role

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_allowance_body import RequestAllowanceBody  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_password(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        password = _parse_password(d.pop("password", UNSET))

        def _parse_requests(data: object) -> list[RequestAllowanceBody] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                requests_type_0 = []
                _requests_type_0 = data
                for requests_type_0_item_data in _requests_type_0:
                    requests_type_0_item = RequestAllowanceBody.from_dict(
                        requests_type_0_item_data
                    )

                    requests_type_0.append(requests_type_0_item)

                return requests_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[RequestAllowanceBody] | None | Unset, data)

        requests = _parse_requests(d.pop("requests", UNSET))

        def _parse_role(data: object) -> None | Unset | UserUpdateBodyRoleType0:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                role_type_0 = check_user_update_body_role_type_0(data)

                return role_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | Unset | UserUpdateBodyRoleType0, data)

        role = _parse_role(d.pop("role", UNSET))

        user_update_body = cls(
            password=password,
            requests=requests,
            role=role,
        )

        user_update_body.additional_properties = d
        return user_update_body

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
