from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.blocklist_entry_response import BlocklistEntryResponse


T = TypeVar("T", bound="PageEnvelopeBlocklistEntryResponse")


@_attrs_define
class PageEnvelopeBlocklistEntryResponse:
    """
    Attributes:
        items (list[BlocklistEntryResponse]):
        page (int):
        page_size (int):
        pages (int):
        total (int):
    """

    items: list[BlocklistEntryResponse]
    page: int
    page_size: int
    pages: int
    total: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.blocklist_entry_response import BlocklistEntryResponse  # noqa: PLC0415

        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)

        page = self.page

        page_size = self.page_size

        pages = self.pages

        total = self.total

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "items": items,
                "page": page,
                "page_size": page_size,
                "pages": pages,
                "total": total,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.blocklist_entry_response import BlocklistEntryResponse  # noqa: PLC0415

        d = dict(src_dict)
        items = []
        _items = d.pop("items")
        for items_item_data in _items:
            items_item = BlocklistEntryResponse.from_dict(items_item_data)

            items.append(items_item)

        page = d.pop("page")

        page_size = d.pop("page_size")

        pages = d.pop("pages")

        total = d.pop("total")

        page_envelope_blocklist_entry_response = cls(
            items=items,
            page=page,
            page_size=page_size,
            pages=pages,
            total=total,
        )

        page_envelope_blocklist_entry_response.additional_properties = d
        return page_envelope_blocklist_entry_response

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
