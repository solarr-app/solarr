from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.item_file_part_response_role import (
    ItemFilePartResponseRole,
    check_item_file_part_response_role,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ItemFilePartResponse")


@_attrs_define
class ItemFilePartResponse:
    """One file of an item (ADR-0091).

    Attributes:
        missing (bool):
        path (str):
        position (int):
        role (ItemFilePartResponseRole):
        size (int | None):
    """

    missing: bool
    path: str
    position: int
    role: ItemFilePartResponseRole
    size: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        missing = self.missing

        path = self.path

        position = self.position

        role: str = self.role

        size: int | None
        size = self.size

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "missing": missing,
                "path": path,
                "position": position,
                "role": role,
                "size": size,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        missing = d.pop("missing")

        path = d.pop("path")

        position = d.pop("position")

        role = check_item_file_part_response_role(d.pop("role"))

        def _parse_size(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        size = _parse_size(d.pop("size"))

        item_file_part_response = cls(
            missing=missing,
            path=path,
            position=position,
            role=role,
            size=size,
        )

        item_file_part_response.additional_properties = d
        return item_file_part_response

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
