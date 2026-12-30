from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="AddTargetBody")


@_attrs_define
class AddTargetBody:
    """Add one discovered title, by the identifier discovery answered with.

    The identifier rather than a candidate document: the host looks the title up
    again before it writes, so a client cannot persist a stale or edited summary,
    and repeating the same body is the same request (``discovery.py``).

        Attributes:
            id (str):
            kind (str):
            namespace (str):
            profile (str):
            root_folder (str):
            minimum_availability (None | str | Unset):
            monitor (None | str | Unset):
            monitored (bool | Unset):  Default: True.
            numbering (None | str | Unset):
            path (None | str | Unset):
    """

    id: str
    kind: str
    namespace: str
    profile: str
    root_folder: str
    minimum_availability: None | str | Unset = UNSET
    monitor: None | str | Unset = UNSET
    monitored: bool | Unset = True
    numbering: None | str | Unset = UNSET
    path: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        kind = self.kind

        namespace = self.namespace

        profile = self.profile

        root_folder = self.root_folder

        minimum_availability: None | str | Unset
        if isinstance(self.minimum_availability, Unset):
            minimum_availability = UNSET
        else:
            minimum_availability = self.minimum_availability

        monitor: None | str | Unset
        if isinstance(self.monitor, Unset):
            monitor = UNSET
        else:
            monitor = self.monitor

        monitored = self.monitored

        numbering: None | str | Unset
        if isinstance(self.numbering, Unset):
            numbering = UNSET
        else:
            numbering = self.numbering

        path: None | str | Unset
        if isinstance(self.path, Unset):
            path = UNSET
        else:
            path = self.path

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "kind": kind,
                "namespace": namespace,
                "profile": profile,
                "root_folder": root_folder,
            }
        )
        if minimum_availability is not UNSET:
            field_dict["minimum_availability"] = minimum_availability
        if monitor is not UNSET:
            field_dict["monitor"] = monitor
        if monitored is not UNSET:
            field_dict["monitored"] = monitored
        if numbering is not UNSET:
            field_dict["numbering"] = numbering
        if path is not UNSET:
            field_dict["path"] = path

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        kind = d.pop("kind")

        namespace = d.pop("namespace")

        profile = d.pop("profile")

        root_folder = d.pop("root_folder")

        def _parse_minimum_availability(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        minimum_availability = _parse_minimum_availability(
            d.pop("minimum_availability", UNSET)
        )

        def _parse_monitor(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        monitor = _parse_monitor(d.pop("monitor", UNSET))

        monitored = d.pop("monitored", UNSET)

        def _parse_numbering(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        numbering = _parse_numbering(d.pop("numbering", UNSET))

        def _parse_path(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        path = _parse_path(d.pop("path", UNSET))

        add_target_body = cls(
            id=id,
            kind=kind,
            namespace=namespace,
            profile=profile,
            root_folder=root_folder,
            minimum_availability=minimum_availability,
            monitor=monitor,
            monitored=monitored,
            numbering=numbering,
            path=path,
        )

        add_target_body.additional_properties = d
        return add_target_body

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
