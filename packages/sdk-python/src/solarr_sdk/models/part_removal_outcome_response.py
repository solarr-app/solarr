from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.part_removal_outcome_response_status import (
    PartRemovalOutcomeResponseStatus,
    check_part_removal_outcome_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="PartRemovalOutcomeResponse")


@_attrs_define
class PartRemovalOutcomeResponse:
    """What happened to one file of an item.

    Attributes:
        error (None | str):
        path (str):
        status (PartRemovalOutcomeResponseStatus):
    """

    error: None | str
    path: str
    status: PartRemovalOutcomeResponseStatus
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        error: None | str
        error = self.error

        path = self.path

        status: str = self.status

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "error": error,
                "path": path,
                "status": status,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_error(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        error = _parse_error(d.pop("error"))

        path = d.pop("path")

        status = check_part_removal_outcome_response_status(d.pop("status"))

        part_removal_outcome_response = cls(
            error=error,
            path=path,
            status=status,
        )

        part_removal_outcome_response.additional_properties = d
        return part_removal_outcome_response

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
