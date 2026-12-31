from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_candidate_response import RequestCandidateResponse


T = TypeVar("T", bound="RequestableCollectionResponse")


@_attrs_define
class RequestableCollectionResponse:
    """
    Attributes:
        items (list[RequestCandidateResponse]):
        overview (str):
        title (str):
    """

    items: list[RequestCandidateResponse]
    overview: str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_candidate_response import RequestCandidateResponse  # noqa: PLC0415

        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)

        overview = self.overview

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "items": items,
                "overview": overview,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_candidate_response import RequestCandidateResponse  # noqa: PLC0415

        d = dict(src_dict)
        items = []
        _items = d.pop("items")
        for items_item_data in _items:
            items_item = RequestCandidateResponse.from_dict(items_item_data)

            items.append(items_item)

        overview = d.pop("overview")

        title = d.pop("title")

        requestable_collection_response = cls(
            items=items,
            overview=overview,
            title=title,
        )

        requestable_collection_response.additional_properties = d
        return requestable_collection_response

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
