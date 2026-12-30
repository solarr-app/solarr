from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.request_holding_response_status import (
    RequestHoldingResponseStatus,
    check_request_holding_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestHoldingResponse")


@_attrs_define
class RequestHoldingResponse:
    """How much of a title, or of one part of it, is already there.

    Attributes:
        files (int):
        items (int):
        so_far (bool):
        status (RequestHoldingResponseStatus):
    """

    files: int
    items: int
    so_far: bool
    status: RequestHoldingResponseStatus
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        files = self.files

        items = self.items

        so_far = self.so_far

        status: str = self.status

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "files": files,
                "items": items,
                "so_far": so_far,
                "status": status,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        files = d.pop("files")

        items = d.pop("items")

        so_far = d.pop("so_far")

        status = check_request_holding_response_status(d.pop("status"))

        request_holding_response = cls(
            files=files,
            items=items,
            so_far=so_far,
            status=status,
        )

        request_holding_response.additional_properties = d
        return request_holding_response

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
