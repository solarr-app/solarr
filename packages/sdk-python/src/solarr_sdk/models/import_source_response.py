from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="ImportSourceResponse")


@_attrs_define
class ImportSourceResponse:
    """
    Attributes:
        enabled (bool):
        key (str):
        name (str):
        plugin_display_name (str):
        plugin_id (str):
        status (str):
    """

    enabled: bool
    key: str
    name: str
    plugin_display_name: str
    plugin_id: str
    status: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        enabled = self.enabled

        key = self.key

        name = self.name

        plugin_display_name = self.plugin_display_name

        plugin_id = self.plugin_id

        status = self.status

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "enabled": enabled,
                "key": key,
                "name": name,
                "plugin_display_name": plugin_display_name,
                "plugin_id": plugin_id,
                "status": status,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        enabled = d.pop("enabled")

        key = d.pop("key")

        name = d.pop("name")

        plugin_display_name = d.pop("plugin_display_name")

        plugin_id = d.pop("plugin_id")

        status = d.pop("status")

        import_source_response = cls(
            enabled=enabled,
            key=key,
            name=name,
            plugin_display_name=plugin_display_name,
            plugin_id=plugin_id,
            status=status,
        )

        import_source_response.additional_properties = d
        return import_source_response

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
