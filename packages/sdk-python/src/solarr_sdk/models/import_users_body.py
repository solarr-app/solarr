from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.import_users_body_role_type_0 import (
    ImportUsersBodyRoleType0,
    check_import_users_body_role_type_0,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_allowance_body import RequestAllowanceBody


T = TypeVar("T", bound="ImportUsersBody")


@_attrs_define
class ImportUsersBody:
    """
    Attributes:
        external_user_ids (list[str]):
        server_key (str):
        requests (list[RequestAllowanceBody] | None | Unset):
        role (ImportUsersBodyRoleType0 | None | Unset):
    """

    external_user_ids: list[str]
    server_key: str
    requests: list[RequestAllowanceBody] | None | Unset = UNSET
    role: ImportUsersBodyRoleType0 | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_allowance_body import RequestAllowanceBody  # noqa: PLC0415

        external_user_ids = self.external_user_ids

        server_key = self.server_key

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

        field_dict.update(
            {
                "external_user_ids": external_user_ids,
                "server_key": server_key,
            }
        )
        if requests is not UNSET:
            field_dict["requests"] = requests
        if role is not UNSET:
            field_dict["role"] = role

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_allowance_body import RequestAllowanceBody  # noqa: PLC0415

        d = dict(src_dict)
        external_user_ids = cast(list[str], d.pop("external_user_ids"))

        server_key = d.pop("server_key")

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

        def _parse_role(data: object) -> ImportUsersBodyRoleType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                role_type_0 = check_import_users_body_role_type_0(data)

                return role_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(ImportUsersBodyRoleType0 | None | Unset, data)

        role = _parse_role(d.pop("role", UNSET))

        import_users_body = cls(
            external_user_ids=external_user_ids,
            server_key=server_key,
            requests=requests,
            role=role,
        )

        return import_users_body
