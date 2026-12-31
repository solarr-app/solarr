from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="ExternalSignInOptionResponse")


@_attrs_define
class ExternalSignInOptionResponse:
    """
    Attributes:
        name (str):
        plugin_display_name (str):
        server_key (str):
        supports_quick_connect (bool):
    """

    name: str
    plugin_display_name: str
    server_key: str
    supports_quick_connect: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        name = self.name

        plugin_display_name = self.plugin_display_name

        server_key = self.server_key

        supports_quick_connect = self.supports_quick_connect

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "name": name,
                "plugin_display_name": plugin_display_name,
                "server_key": server_key,
                "supports_quick_connect": supports_quick_connect,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        name = d.pop("name")

        plugin_display_name = d.pop("plugin_display_name")

        server_key = d.pop("server_key")

        supports_quick_connect = d.pop("supports_quick_connect")

        external_sign_in_option_response = cls(
            name=name,
            plugin_display_name=plugin_display_name,
            server_key=server_key,
            supports_quick_connect=supports_quick_connect,
        )

        external_sign_in_option_response.additional_properties = d
        return external_sign_in_option_response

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
