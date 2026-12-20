from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="ItemGroupResponse")


@_attrs_define
class ItemGroupResponse:
    """The section one item sits in, as its media type divides the target.

    Null on the item where the media type states no division. ``kind`` and
    ``number`` are the machine-readable half and ``label`` is the host's own
    words for the same fact, so a client renders a division it knows in its
    reader's language and shows the host's heading for one it has never seen.

        Attributes:
            key (str):
            kind (str):
            label (str):
            number (int | None):
            order (int):
    """

    key: str
    kind: str
    label: str
    number: int | None
    order: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        key = self.key

        kind = self.kind

        label = self.label

        number: int | None
        number = self.number

        order = self.order

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "key": key,
                "kind": kind,
                "label": label,
                "number": number,
                "order": order,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        key = d.pop("key")

        kind = d.pop("kind")

        label = d.pop("label")

        def _parse_number(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        number = _parse_number(d.pop("number"))

        order = d.pop("order")

        item_group_response = cls(
            key=key,
            kind=kind,
            label=label,
            number=number,
            order=order,
        )

        item_group_response.additional_properties = d
        return item_group_response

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
