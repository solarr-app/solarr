from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.diagnostic_entry_response_level import (
    DiagnosticEntryResponseLevel,
    check_diagnostic_entry_response_level,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="DiagnosticEntryResponse")


@_attrs_define
class DiagnosticEntryResponse:
    """One redacted host log record.

    Attributes:
        component (str):
        id (int):
        level (DiagnosticEntryResponseLevel):
        message (str):
        time (str):
    """

    component: str
    id: int
    level: DiagnosticEntryResponseLevel
    message: str
    time: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        component = self.component

        id = self.id

        level: str = self.level

        message = self.message

        time = self.time

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "component": component,
                "id": id,
                "level": level,
                "message": message,
                "time": time,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        component = d.pop("component")

        id = d.pop("id")

        level = check_diagnostic_entry_response_level(d.pop("level"))

        message = d.pop("message")

        time = d.pop("time")

        diagnostic_entry_response = cls(
            component=component,
            id=id,
            level=level,
            message=message,
            time=time,
        )

        diagnostic_entry_response.additional_properties = d
        return diagnostic_entry_response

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
