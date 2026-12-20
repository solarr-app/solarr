from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.diagnostic_entry_response import DiagnosticEntryResponse


T = TypeVar("T", bound="DiagnosticEntryPageResponse")


@_attrs_define
class DiagnosticEntryPageResponse:
    """A page of the bounded diagnostic log, newest first.

    ``components`` lists every component present in the retained log, and
    ``capacity`` is how many entries the host retains at most.

        Attributes:
            capacity (int):
            components (list[str]):
            items (list[DiagnosticEntryResponse]):
            page (int):
            page_size (int):
            pages (int):
            total (int):
    """

    capacity: int
    components: list[str]
    items: list[DiagnosticEntryResponse]
    page: int
    page_size: int
    pages: int
    total: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.diagnostic_entry_response import DiagnosticEntryResponse  # noqa: PLC0415

        capacity = self.capacity

        components = self.components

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
                "capacity": capacity,
                "components": components,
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
        from ..models.diagnostic_entry_response import DiagnosticEntryResponse  # noqa: PLC0415

        d = dict(src_dict)
        capacity = d.pop("capacity")

        components = cast(list[str], d.pop("components"))

        items = []
        _items = d.pop("items")
        for items_item_data in _items:
            items_item = DiagnosticEntryResponse.from_dict(items_item_data)

            items.append(items_item)

        page = d.pop("page")

        page_size = d.pop("page_size")

        pages = d.pop("pages")

        total = d.pop("total")

        diagnostic_entry_page_response = cls(
            capacity=capacity,
            components=components,
            items=items,
            page=page,
            page_size=page_size,
            pages=pages,
            total=total,
        )

        diagnostic_entry_page_response.additional_properties = d
        return diagnostic_entry_page_response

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
