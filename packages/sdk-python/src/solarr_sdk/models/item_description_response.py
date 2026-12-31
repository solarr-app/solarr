from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="ItemDescriptionResponse")


@_attrs_define
class ItemDescriptionResponse:
    """What the stored metadata tells of one item beyond its name and date.

    Attributes:
        has_image (bool):
        item (str):
        overview (str):
    """

    has_image: bool
    item: str
    overview: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        has_image = self.has_image

        item = self.item

        overview = self.overview

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "has_image": has_image,
                "item": item,
                "overview": overview,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        has_image = d.pop("has_image")

        item = d.pop("item")

        overview = d.pop("overview")

        item_description_response = cls(
            has_image=has_image,
            item=item,
            overview=overview,
        )

        item_description_response.additional_properties = d
        return item_description_response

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
