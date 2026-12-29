from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.plugin_manifest_response_configuration_schema import (
        PluginManifestResponseConfigurationSchema,
    )


T = TypeVar("T", bound="PluginManifestResponse")


@_attrs_define
class PluginManifestResponse:
    """One installed plugin, as its manifest declares itself.

    Attributes:
        capabilities (list[str]):
        config_schema_version (int):
        configuration_schema (PluginManifestResponseConfigurationSchema): The plugin's configuration as a JSON Schema
            2020-12 object: string properties in the order a form asks for them, with title, description, examples, default,
            writeOnly for secrets, oneOf/const for choices and media_kind for a field only one media kind uses.
        contract_version (int):
        display_name (None | str):
        implementation_version (str):
        kind (str):
        plugin_id (str):
    """

    capabilities: list[str]
    config_schema_version: int
    configuration_schema: PluginManifestResponseConfigurationSchema
    contract_version: int
    display_name: None | str
    implementation_version: str
    kind: str
    plugin_id: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.plugin_manifest_response_configuration_schema import (
            PluginManifestResponseConfigurationSchema,  # noqa: PLC0415
        )

        capabilities = self.capabilities

        config_schema_version = self.config_schema_version

        configuration_schema = self.configuration_schema.to_dict()

        contract_version = self.contract_version

        display_name: None | str
        display_name = self.display_name

        implementation_version = self.implementation_version

        kind = self.kind

        plugin_id = self.plugin_id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "capabilities": capabilities,
                "config_schema_version": config_schema_version,
                "configuration_schema": configuration_schema,
                "contract_version": contract_version,
                "display_name": display_name,
                "implementation_version": implementation_version,
                "kind": kind,
                "plugin_id": plugin_id,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.plugin_manifest_response_configuration_schema import (
            PluginManifestResponseConfigurationSchema,  # noqa: PLC0415
        )

        d = dict(src_dict)
        capabilities = cast(list[str], d.pop("capabilities"))

        config_schema_version = d.pop("config_schema_version")

        configuration_schema = PluginManifestResponseConfigurationSchema.from_dict(
            d.pop("configuration_schema")
        )

        contract_version = d.pop("contract_version")

        def _parse_display_name(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        display_name = _parse_display_name(d.pop("display_name"))

        implementation_version = d.pop("implementation_version")

        kind = d.pop("kind")

        plugin_id = d.pop("plugin_id")

        plugin_manifest_response = cls(
            capabilities=capabilities,
            config_schema_version=config_schema_version,
            configuration_schema=configuration_schema,
            contract_version=contract_version,
            display_name=display_name,
            implementation_version=implementation_version,
            kind=kind,
            plugin_id=plugin_id,
        )

        plugin_manifest_response.additional_properties = d
        return plugin_manifest_response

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
