from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.disk_location_response import DiskLocationResponse


T = TypeVar("T", bound="DiskSpaceResponse")


@_attrs_define
class DiskSpaceResponse:
    """One filesystem with every configured location on it.

    ``free_bytes`` and ``total_bytes`` are null when the location could not be
    read within the local check deadline (missing, unreadable or hung).

        Attributes:
            free_bytes (int | None):
            locations (list[DiskLocationResponse]):
            total_bytes (int | None):
    """

    free_bytes: int | None
    locations: list[DiskLocationResponse]
    total_bytes: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.disk_location_response import DiskLocationResponse  # noqa: PLC0415

        free_bytes: int | None
        free_bytes = self.free_bytes

        locations = []
        for locations_item_data in self.locations:
            locations_item = locations_item_data.to_dict()
            locations.append(locations_item)

        total_bytes: int | None
        total_bytes = self.total_bytes

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "free_bytes": free_bytes,
                "locations": locations,
                "total_bytes": total_bytes,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.disk_location_response import DiskLocationResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_free_bytes(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        free_bytes = _parse_free_bytes(d.pop("free_bytes"))

        locations = []
        _locations = d.pop("locations")
        for locations_item_data in _locations:
            locations_item = DiskLocationResponse.from_dict(locations_item_data)

            locations.append(locations_item)

        def _parse_total_bytes(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        total_bytes = _parse_total_bytes(d.pop("total_bytes"))

        disk_space_response = cls(
            free_bytes=free_bytes,
            locations=locations,
            total_bytes=total_bytes,
        )

        disk_space_response.additional_properties = d
        return disk_space_response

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
