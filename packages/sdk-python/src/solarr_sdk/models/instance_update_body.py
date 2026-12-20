from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.instance_update_body_configuration import (
        InstanceUpdateBodyConfiguration,
    )


T = TypeVar("T", bound="InstanceUpdateBody")


@_attrs_define
class InstanceUpdateBody:
    """
    Attributes:
        configuration (InstanceUpdateBodyConfiguration):
        key (str):
        name (str):
        plugin_id (str):
        config_schema_version (int | Unset):  Default: 1.
        enabled (bool | Unset):  Default: True.
        notification_events (list[str] | None | Unset):
        provenance (None | str | Unset):
        retain_secret_fields (list[str] | Unset):
        tag_ids (list[int] | Unset):
    """

    configuration: InstanceUpdateBodyConfiguration
    key: str
    name: str
    plugin_id: str
    config_schema_version: int | Unset = 1
    enabled: bool | Unset = True
    notification_events: list[str] | None | Unset = UNSET
    provenance: None | str | Unset = UNSET
    retain_secret_fields: list[str] | Unset = UNSET
    tag_ids: list[int] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.instance_update_body_configuration import (
            InstanceUpdateBodyConfiguration,  # noqa: PLC0415
        )

        configuration = self.configuration.to_dict()

        key = self.key

        name = self.name

        plugin_id = self.plugin_id

        config_schema_version = self.config_schema_version

        enabled = self.enabled

        notification_events: list[str] | None | Unset
        if isinstance(self.notification_events, Unset):
            notification_events = UNSET
        elif isinstance(self.notification_events, list):
            notification_events = self.notification_events

        else:
            notification_events = self.notification_events

        provenance: None | str | Unset
        if isinstance(self.provenance, Unset):
            provenance = UNSET
        else:
            provenance = self.provenance

        retain_secret_fields: list[str] | Unset = UNSET
        if not isinstance(self.retain_secret_fields, Unset):
            retain_secret_fields = self.retain_secret_fields

        tag_ids: list[int] | Unset = UNSET
        if not isinstance(self.tag_ids, Unset):
            tag_ids = self.tag_ids

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "configuration": configuration,
                "key": key,
                "name": name,
                "plugin_id": plugin_id,
            }
        )
        if config_schema_version is not UNSET:
            field_dict["config_schema_version"] = config_schema_version
        if enabled is not UNSET:
            field_dict["enabled"] = enabled
        if notification_events is not UNSET:
            field_dict["notification_events"] = notification_events
        if provenance is not UNSET:
            field_dict["provenance"] = provenance
        if retain_secret_fields is not UNSET:
            field_dict["retain_secret_fields"] = retain_secret_fields
        if tag_ids is not UNSET:
            field_dict["tag_ids"] = tag_ids

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.instance_update_body_configuration import (
            InstanceUpdateBodyConfiguration,  # noqa: PLC0415
        )

        d = dict(src_dict)
        configuration = InstanceUpdateBodyConfiguration.from_dict(
            d.pop("configuration")
        )

        key = d.pop("key")

        name = d.pop("name")

        plugin_id = d.pop("plugin_id")

        config_schema_version = d.pop("config_schema_version", UNSET)

        enabled = d.pop("enabled", UNSET)

        def _parse_notification_events(data: object) -> list[str] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                notification_events_type_0 = cast(list[str], data)

                return notification_events_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[str] | None | Unset, data)

        notification_events = _parse_notification_events(
            d.pop("notification_events", UNSET)
        )

        def _parse_provenance(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        provenance = _parse_provenance(d.pop("provenance", UNSET))

        retain_secret_fields = cast(list[str], d.pop("retain_secret_fields", UNSET))

        tag_ids = cast(list[int], d.pop("tag_ids", UNSET))

        instance_update_body = cls(
            configuration=configuration,
            key=key,
            name=name,
            plugin_id=plugin_id,
            config_schema_version=config_schema_version,
            enabled=enabled,
            notification_events=notification_events,
            provenance=provenance,
            retain_secret_fields=retain_secret_fields,
            tag_ids=tag_ids,
        )

        instance_update_body.additional_properties = d
        return instance_update_body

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
