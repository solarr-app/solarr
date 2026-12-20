from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.rejected_release_response_category import (
    RejectedReleaseResponseCategory,
    check_rejected_release_response_category,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="RejectedReleaseResponse")


@_attrs_define
class RejectedReleaseResponse:
    """One release a search refused, and the host's own reason for refusing it.

    Attributes:
        category (RejectedReleaseResponseCategory):
        indexer (str):
        reason (str):
        title (str):
    """

    category: RejectedReleaseResponseCategory
    indexer: str
    reason: str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        category: str = self.category

        indexer = self.indexer

        reason = self.reason

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "category": category,
                "indexer": indexer,
                "reason": reason,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        category = check_rejected_release_response_category(d.pop("category"))

        indexer = d.pop("indexer")

        reason = d.pop("reason")

        title = d.pop("title")

        rejected_release_response = cls(
            category=category,
            indexer=indexer,
            reason=reason,
            title=title,
        )

        rejected_release_response.additional_properties = d
        return rejected_release_response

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
