from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="AcquisitionReleaseResponse")


@_attrs_define
class AcquisitionReleaseResponse:
    """The release an acquisition is carrying, once it has one.

    Attributes:
        protocol (str):
        seeders (int | None):
        size (int | None):
        title (str):
    """

    protocol: str
    seeders: int | None
    size: int | None
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        protocol = self.protocol

        seeders: int | None
        seeders = self.seeders

        size: int | None
        size = self.size

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "protocol": protocol,
                "seeders": seeders,
                "size": size,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        protocol = d.pop("protocol")

        def _parse_seeders(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        seeders = _parse_seeders(d.pop("seeders"))

        def _parse_size(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        size = _parse_size(d.pop("size"))

        title = d.pop("title")

        acquisition_release_response = cls(
            protocol=protocol,
            seeders=seeders,
            size=size,
            title=title,
        )

        acquisition_release_response.additional_properties = d
        return acquisition_release_response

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
