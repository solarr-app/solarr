from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_candidate_response import RequestCandidateResponse


T = TypeVar("T", bound="DiscoverRequestableResponse")


@_attrs_define
class DiscoverRequestableResponse:
    """
    Attributes:
        has_more (bool):
        items (list[RequestCandidateResponse]):
        unavailable_kinds (list[str]):
        unsupported_kinds (list[str]):
    """

    has_more: bool
    items: list[RequestCandidateResponse]
    unavailable_kinds: list[str]
    unsupported_kinds: list[str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_candidate_response import RequestCandidateResponse  # noqa: PLC0415

        has_more = self.has_more

        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)

        unavailable_kinds = self.unavailable_kinds

        unsupported_kinds = self.unsupported_kinds

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "has_more": has_more,
                "items": items,
                "unavailable_kinds": unavailable_kinds,
                "unsupported_kinds": unsupported_kinds,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_candidate_response import RequestCandidateResponse  # noqa: PLC0415

        d = dict(src_dict)
        has_more = d.pop("has_more")

        items = []
        _items = d.pop("items")
        for items_item_data in _items:
            items_item = RequestCandidateResponse.from_dict(items_item_data)

            items.append(items_item)

        unavailable_kinds = cast(list[str], d.pop("unavailable_kinds"))

        unsupported_kinds = cast(list[str], d.pop("unsupported_kinds"))

        discover_requestable_response = cls(
            has_more=has_more,
            items=items,
            unavailable_kinds=unavailable_kinds,
            unsupported_kinds=unsupported_kinds,
        )

        discover_requestable_response.additional_properties = d
        return discover_requestable_response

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
