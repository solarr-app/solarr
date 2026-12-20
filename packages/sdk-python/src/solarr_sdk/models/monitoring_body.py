from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.monitoring_body_preset_type_0 import (
    MonitoringBodyPresetType0,
    check_monitoring_body_preset_type_0,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.monitoring_body_items import MonitoringBodyItems


T = TypeVar("T", bound="MonitoringBody")


@_attrs_define
class MonitoringBody:
    """What the host should watch for one target, and for which of its items.

    Both fields are optional and both default to saying nothing: omitting
    ``monitored`` edits only the items named, and omitting ``items`` edits only
    the target. That is what makes repeating a request a no-op rather than a
    silent reset of whatever the body did not mention.

        Attributes:
            items (MonitoringBodyItems | Unset):
            monitored (bool | None | Unset):
            preset (MonitoringBodyPresetType0 | None | Unset):
    """

    items: MonitoringBodyItems | Unset = UNSET
    monitored: bool | None | Unset = UNSET
    preset: MonitoringBodyPresetType0 | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.monitoring_body_items import MonitoringBodyItems  # noqa: PLC0415

        items: dict[str, Any] | Unset = UNSET
        if not isinstance(self.items, Unset):
            items = self.items.to_dict()

        monitored: bool | None | Unset
        if isinstance(self.monitored, Unset):
            monitored = UNSET
        else:
            monitored = self.monitored

        preset: None | str | Unset
        if isinstance(self.preset, Unset):
            preset = UNSET
        elif isinstance(self.preset, str):
            preset = self.preset
        else:
            preset = self.preset

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if items is not UNSET:
            field_dict["items"] = items
        if monitored is not UNSET:
            field_dict["monitored"] = monitored
        if preset is not UNSET:
            field_dict["preset"] = preset

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.monitoring_body_items import MonitoringBodyItems  # noqa: PLC0415

        d = dict(src_dict)
        _items = d.pop("items", UNSET)
        items: MonitoringBodyItems | Unset
        if isinstance(_items, Unset):
            items = UNSET
        else:
            items = MonitoringBodyItems.from_dict(_items)

        def _parse_monitored(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        monitored = _parse_monitored(d.pop("monitored", UNSET))

        def _parse_preset(data: object) -> MonitoringBodyPresetType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                preset_type_0 = check_monitoring_body_preset_type_0(data)

                return preset_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(MonitoringBodyPresetType0 | None | Unset, data)

        preset = _parse_preset(d.pop("preset", UNSET))

        monitoring_body = cls(
            items=items,
            monitored=monitored,
            preset=preset,
        )

        monitoring_body.additional_properties = d
        return monitoring_body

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
