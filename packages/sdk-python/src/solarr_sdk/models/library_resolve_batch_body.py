from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.library_resolve_batch_item import LibraryResolveBatchItem


T = TypeVar("T", bound="LibraryResolveBatchBody")


@_attrs_define
class LibraryResolveBatchBody:
    """Bounded local-only batch lookup of external identifiers.

    Attributes:
        items (list[LibraryResolveBatchItem]):
    """

    items: list[LibraryResolveBatchItem]

    def to_dict(self) -> dict[str, Any]:
        from ..models.library_resolve_batch_item import LibraryResolveBatchItem  # noqa: PLC0415

        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "items": items,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.library_resolve_batch_item import LibraryResolveBatchItem  # noqa: PLC0415

        d = dict(src_dict)
        items = []
        _items = d.pop("items")
        for items_item_data in _items:
            items_item = LibraryResolveBatchItem.from_dict(items_item_data)

            items.append(items_item)

        library_resolve_batch_body = cls(
            items=items,
        )

        return library_resolve_batch_body
