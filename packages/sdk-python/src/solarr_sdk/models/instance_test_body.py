from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.instance_test_body_configuration import InstanceTestBodyConfiguration


T = TypeVar("T", bound="InstanceTestBody")


@_attrs_define
class InstanceTestBody:
    """
    Attributes:
        configuration (InstanceTestBodyConfiguration):
        plugin_id (str):
        config_schema_version (int | Unset):  Default: 1.
        instance_key (None | str | Unset):
        retain_secret_fields (list[str] | Unset):
    """

    configuration: InstanceTestBodyConfiguration
    plugin_id: str
    config_schema_version: int | Unset = 1
    instance_key: None | str | Unset = UNSET
    retain_secret_fields: list[str] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.instance_test_body_configuration import (
            InstanceTestBodyConfiguration,  # noqa: PLC0415
        )

        configuration = self.configuration.to_dict()

        plugin_id = self.plugin_id

        config_schema_version = self.config_schema_version

        instance_key: None | str | Unset
        if isinstance(self.instance_key, Unset):
            instance_key = UNSET
        else:
            instance_key = self.instance_key

        retain_secret_fields: list[str] | Unset = UNSET
        if not isinstance(self.retain_secret_fields, Unset):
            retain_secret_fields = self.retain_secret_fields

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "configuration": configuration,
                "plugin_id": plugin_id,
            }
        )
        if config_schema_version is not UNSET:
            field_dict["config_schema_version"] = config_schema_version
        if instance_key is not UNSET:
            field_dict["instance_key"] = instance_key
        if retain_secret_fields is not UNSET:
            field_dict["retain_secret_fields"] = retain_secret_fields

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.instance_test_body_configuration import (
            InstanceTestBodyConfiguration,  # noqa: PLC0415
        )

        d = dict(src_dict)
        configuration = InstanceTestBodyConfiguration.from_dict(d.pop("configuration"))

        plugin_id = d.pop("plugin_id")

        config_schema_version = d.pop("config_schema_version", UNSET)

        def _parse_instance_key(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        instance_key = _parse_instance_key(d.pop("instance_key", UNSET))

        retain_secret_fields = cast(list[str], d.pop("retain_secret_fields", UNSET))

        instance_test_body = cls(
            configuration=configuration,
            plugin_id=plugin_id,
            config_schema_version=config_schema_version,
            instance_key=instance_key,
            retain_secret_fields=retain_secret_fields,
        )

        instance_test_body.additional_properties = d
        return instance_test_body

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
