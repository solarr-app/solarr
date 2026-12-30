from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.user_body_role import UserBodyRole, check_user_body_role
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_allowance_body import RequestAllowanceBody


T = TypeVar("T", bound="UserBody")


@_attrs_define
class UserBody:
    """``setup_code`` is the one-time code from the log that a caller without
    a credential needs to create the first administrator (ADR-0066).

        Attributes:
            password (str):
            role (UserBodyRole):
            username (str):
            requests (list[RequestAllowanceBody] | None | Unset):
            setup_code (None | str | Unset):
    """

    password: str
    role: UserBodyRole
    username: str
    requests: list[RequestAllowanceBody] | None | Unset = UNSET
    setup_code: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_allowance_body import RequestAllowanceBody  # noqa: PLC0415

        password = self.password

        role: str = self.role

        username = self.username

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
        if requests is not UNSET:
            field_dict["requests"] = requests
        if setup_code is not UNSET:
            field_dict["setup_code"] = setup_code

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_allowance_body import RequestAllowanceBody  # noqa: PLC0415

        d = dict(src_dict)
        password = d.pop("password")

        role = check_user_body_role(d.pop("role"))

        username = d.pop("username")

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
            requests=requests,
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
