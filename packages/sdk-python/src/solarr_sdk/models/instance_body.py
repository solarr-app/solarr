from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.instance_body_configuration import InstanceBodyConfiguration


T = TypeVar("T", bound="InstanceBody")


@_attrs_define
class InstanceBody:
    """
    Attributes:
        configuration (InstanceBodyConfiguration):
        name (str):
        plugin_id (str):
        config_schema_version (int | Unset):  Default: 1.
        enabled (bool | Unset):  Default: True.
        key (None | str | Unset):
        notification_events (list[str] | None | Unset):
        provenance (None | str | Unset):
        tag_ids (list[int] | Unset):
    """

    configuration: InstanceBodyConfiguration
    name: str
    plugin_id: str
    config_schema_version: int | Unset = 1
    enabled: bool | Unset = True
    key: None | str | Unset = UNSET
    notification_events: list[str] | None | Unset = UNSET
    provenance: None | str | Unset = UNSET
    tag_ids: list[int] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.instance_body_configuration import InstanceBodyConfiguration  # noqa: PLC0415

        configuration = self.configuration.to_dict()

        name = self.name

        plugin_id = self.plugin_id

        config_schema_version = self.config_schema_version

        enabled = self.enabled

        key: None | str | Unset
        if isinstance(self.key, Unset):
            key = UNSET
        else:
            key = self.key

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

        tag_ids: list[int] | Unset = UNSET
        if not isinstance(self.tag_ids, Unset):
            tag_ids = self.tag_ids

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "configuration": configuration,
                "name": name,
                "plugin_id": plugin_id,
            }
        )
        if config_schema_version is not UNSET:
            field_dict["config_schema_version"] = config_schema_version
        if enabled is not UNSET:
            field_dict["enabled"] = enabled
        if key is not UNSET:
            field_dict["key"] = key
        if notification_events is not UNSET:
            field_dict["notification_events"] = notification_events
        if provenance is not UNSET:
            field_dict["provenance"] = provenance
        if tag_ids is not UNSET:
            field_dict["tag_ids"] = tag_ids

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.instance_body_configuration import InstanceBodyConfiguration  # noqa: PLC0415

        d = dict(src_dict)
        configuration = InstanceBodyConfiguration.from_dict(d.pop("configuration"))

        name = d.pop("name")

        plugin_id = d.pop("plugin_id")

        config_schema_version = d.pop("config_schema_version", UNSET)

        enabled = d.pop("enabled", UNSET)

        def _parse_key(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        key = _parse_key(d.pop("key", UNSET))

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

        tag_ids = cast(list[int], d.pop("tag_ids", UNSET))

        instance_body = cls(
            configuration=configuration,
            name=name,
            plugin_id=plugin_id,
            config_schema_version=config_schema_version,
            enabled=enabled,
            key=key,
            notification_events=notification_events,
            provenance=provenance,
            tag_ids=tag_ids,
        )

        instance_body.additional_properties = d
        return instance_body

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
