from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.monitoring_action_response_preset import (
    MonitoringActionResponsePreset,
    check_monitoring_action_response_preset,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="MonitoringActionResponse")


@_attrs_define
class MonitoringActionResponse:
    """The target-wide catalog and state committed by a monitoring preset.

    Attributes:
        item_count (int):
        missing_item_count (int):
        monitored_item_count (int):
        preset (MonitoringActionResponsePreset):
        target_monitored (bool):
    """

    item_count: int
    missing_item_count: int
    monitored_item_count: int
    preset: MonitoringActionResponsePreset
    target_monitored: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        item_count = self.item_count

        missing_item_count = self.missing_item_count

        monitored_item_count = self.monitored_item_count

        preset: str = self.preset

        target_monitored = self.target_monitored

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "item_count": item_count,
                "missing_item_count": missing_item_count,
                "monitored_item_count": monitored_item_count,
                "preset": preset,
                "target_monitored": target_monitored,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        item_count = d.pop("item_count")

        missing_item_count = d.pop("missing_item_count")

        monitored_item_count = d.pop("monitored_item_count")

        preset = check_monitoring_action_response_preset(d.pop("preset"))

        target_monitored = d.pop("target_monitored")

        monitoring_action_response = cls(
            item_count=item_count,
            missing_item_count=missing_item_count,
            monitored_item_count=monitored_item_count,
            preset=preset,
            target_monitored=target_monitored,
        )

        monitoring_action_response.additional_properties = d
        return monitoring_action_response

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
