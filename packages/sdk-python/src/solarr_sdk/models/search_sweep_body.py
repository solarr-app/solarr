from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="SearchSweepBody")


@_attrs_define
class SearchSweepBody:
    """
    Attributes:
        budget (int):
        enabled (bool):
        interval_hours (int):
    """

    budget: int
    enabled: bool
    interval_hours: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        budget = self.budget

        enabled = self.enabled

        interval_hours = self.interval_hours

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "budget": budget,
                "enabled": enabled,
                "interval_hours": interval_hours,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        budget = d.pop("budget")

        enabled = d.pop("enabled")

        interval_hours = d.pop("interval_hours")

        search_sweep_body = cls(
            budget=budget,
            enabled=enabled,
            interval_hours=interval_hours,
        )

        search_sweep_body.additional_properties = d
        return search_sweep_body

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
