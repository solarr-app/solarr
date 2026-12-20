from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.disk_location_response_kind import (
    DiskLocationResponseKind,
    check_disk_location_response_kind,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="DiskLocationResponse")


@_attrs_define
class DiskLocationResponse:
    """A configured storage location: the data directory or a root folder.

    Attributes:
        key (None | str):
        kind (DiskLocationResponseKind):
        path (str):
    """

    key: None | str
    kind: DiskLocationResponseKind
    path: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        key: None | str
        key = self.key

        kind: str = self.kind

        path = self.path

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "key": key,
                "kind": kind,
                "path": path,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_key(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        key = _parse_key(d.pop("key"))

        kind = check_disk_location_response_kind(d.pop("kind"))

        path = d.pop("path")

        disk_location_response = cls(
            key=key,
            kind=kind,
            path=path,
        )

        disk_location_response.additional_properties = d
        return disk_location_response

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
