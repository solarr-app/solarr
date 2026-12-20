from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="TargetAvailabilityResponse")


@_attrs_define
class TargetAvailabilityResponse:
    """When automatic acquisition may grab a target's items (ADR-0060).

    Stages are the owning module's vocabulary: for a movie, ``announced``,
    ``in_cinemas`` and ``released``. ``available`` is today's verdict; a
    search a person starts is never held back by it. ``dated`` is false when
    the provider dates no release at all, so the title waits on no known date.

        Attributes:
            available (bool):
            dated (bool):
            minimum (str):
            stages (list[str]):
    """

    available: bool
    dated: bool
    minimum: str
    stages: list[str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        available = self.available

        dated = self.dated

        minimum = self.minimum

        stages = self.stages

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "available": available,
                "dated": dated,
                "minimum": minimum,
                "stages": stages,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        available = d.pop("available")

        dated = d.pop("dated")

        minimum = d.pop("minimum")

        stages = cast(list[str], d.pop("stages"))

        target_availability_response = cls(
            available=available,
            dated=dated,
            minimum=minimum,
            stages=stages,
        )

        target_availability_response.additional_properties = d
        return target_availability_response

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
