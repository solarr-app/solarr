from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.disk_space_response import DiskSpaceResponse


T = TypeVar("T", bound="HostStatusResponse")


@_attrs_define
class HostStatusResponse:
    """What this host is, since when it runs, and the space where it keeps files.

    Attributes:
        data_directory (str):
        disks (list[DiskSpaceResponse]):
        python_version (str):
        sqlite_version (str):
        started_at (str):
        uptime_seconds (int):
        version (str):
    """

    data_directory: str
    disks: list[DiskSpaceResponse]
    python_version: str
    sqlite_version: str
    started_at: str
    uptime_seconds: int
    version: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.disk_space_response import DiskSpaceResponse  # noqa: PLC0415

        data_directory = self.data_directory

        disks = []
        for disks_item_data in self.disks:
            disks_item = disks_item_data.to_dict()
            disks.append(disks_item)

        python_version = self.python_version

        sqlite_version = self.sqlite_version

        started_at = self.started_at

        uptime_seconds = self.uptime_seconds

        version = self.version

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "data_directory": data_directory,
                "disks": disks,
                "python_version": python_version,
                "sqlite_version": sqlite_version,
                "started_at": started_at,
                "uptime_seconds": uptime_seconds,
                "version": version,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.disk_space_response import DiskSpaceResponse  # noqa: PLC0415

        d = dict(src_dict)
        data_directory = d.pop("data_directory")

        disks = []
        _disks = d.pop("disks")
        for disks_item_data in _disks:
            disks_item = DiskSpaceResponse.from_dict(disks_item_data)

            disks.append(disks_item)

        python_version = d.pop("python_version")

        sqlite_version = d.pop("sqlite_version")

        started_at = d.pop("started_at")

        uptime_seconds = d.pop("uptime_seconds")

        version = d.pop("version")

        host_status_response = cls(
            data_directory=data_directory,
            disks=disks,
            python_version=python_version,
            sqlite_version=sqlite_version,
            started_at=started_at,
            uptime_seconds=uptime_seconds,
            version=version,
        )

        host_status_response.additional_properties = d
        return host_status_response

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
