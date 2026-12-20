from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.plugin_instance_response_configuration import (
        PluginInstanceResponseConfiguration,
    )


T = TypeVar("T", bound="PluginInstanceResponse")


@_attrs_define
class PluginInstanceResponse:
    """One configured instance of a plugin, and how the host is holding it.

    ``configuration`` is the host's normalized configuration with every
    manifest-declared secret field masked; the stored secret is never read
    back, so a client that redisplays this document cannot leak one.

        Attributes:
            config_schema_version (int):
            configuration (PluginInstanceResponseConfiguration):
            enabled (bool):
            id (int | None):
            key (str):
            message (str):
            name (str):
            plugin_display_name (None | str): What the instance's plugin calls itself; null when it names nothing or is no
                longer installed.
            plugin_id (str):
            provenance (None | str):
            status (str):
            notification_events (list[str] | None | Unset):
            tag_ids (list[int] | Unset):
    """

    config_schema_version: int
    configuration: PluginInstanceResponseConfiguration
    enabled: bool
    id: int | None
    key: str
    message: str
    name: str
    plugin_display_name: None | str
    plugin_id: str
    provenance: None | str
    status: str
    notification_events: list[str] | None | Unset = UNSET
    tag_ids: list[int] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.plugin_instance_response_configuration import (
            PluginInstanceResponseConfiguration,  # noqa: PLC0415
        )

        config_schema_version = self.config_schema_version

        configuration = self.configuration.to_dict()

        enabled = self.enabled

        id: int | None
        id = self.id

        key = self.key

        message = self.message

        name = self.name

        plugin_display_name: None | str
        plugin_display_name = self.plugin_display_name

        plugin_id = self.plugin_id

        provenance: None | str
        provenance = self.provenance

        status = self.status

        notification_events: list[str] | None | Unset
        if isinstance(self.notification_events, Unset):
            notification_events = UNSET
        elif isinstance(self.notification_events, list):
            notification_events = self.notification_events

        else:
            notification_events = self.notification_events

        tag_ids: list[int] | Unset = UNSET
        if not isinstance(self.tag_ids, Unset):
            tag_ids = self.tag_ids

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "config_schema_version": config_schema_version,
                "configuration": configuration,
                "enabled": enabled,
                "id": id,
                "key": key,
                "message": message,
                "name": name,
                "plugin_display_name": plugin_display_name,
                "plugin_id": plugin_id,
                "provenance": provenance,
                "status": status,
            }
        )
        if notification_events is not UNSET:
            field_dict["notification_events"] = notification_events
        if tag_ids is not UNSET:
            field_dict["tag_ids"] = tag_ids

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.plugin_instance_response_configuration import (
            PluginInstanceResponseConfiguration,  # noqa: PLC0415
        )

        d = dict(src_dict)
        config_schema_version = d.pop("config_schema_version")

        configuration = PluginInstanceResponseConfiguration.from_dict(
            d.pop("configuration")
        )

        enabled = d.pop("enabled")

        def _parse_id(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        id = _parse_id(d.pop("id"))

        key = d.pop("key")

        message = d.pop("message")

        name = d.pop("name")

        def _parse_plugin_display_name(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        plugin_display_name = _parse_plugin_display_name(d.pop("plugin_display_name"))

        plugin_id = d.pop("plugin_id")

        def _parse_provenance(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        provenance = _parse_provenance(d.pop("provenance"))

        status = d.pop("status")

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

        tag_ids = cast(list[int], d.pop("tag_ids", UNSET))

        plugin_instance_response = cls(
            config_schema_version=config_schema_version,
            configuration=configuration,
            enabled=enabled,
            id=id,
            key=key,
            message=message,
            name=name,
            plugin_display_name=plugin_display_name,
            plugin_id=plugin_id,
            provenance=provenance,
            status=status,
            notification_events=notification_events,
            tag_ids=tag_ids,
        )

        plugin_instance_response.additional_properties = d
        return plugin_instance_response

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
