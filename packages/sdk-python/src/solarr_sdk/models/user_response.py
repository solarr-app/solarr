from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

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
    """

    created_at: datetime.datetime
    id: int
    requests: list[RequestAllowanceResponse] | None
    role: UserResponseRole
    updated_at: datetime.datetime
    username: str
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

        user_response = cls(
            created_at=created_at,
            id=id,
            requests=requests,
            role=role,
            updated_at=updated_at,
            username=username,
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
