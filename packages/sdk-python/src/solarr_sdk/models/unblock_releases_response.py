from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.blocklist_entry_response import BlocklistEntryResponse


T = TypeVar("T", bound="UnblockReleasesResponse")


@_attrs_define
class UnblockReleasesResponse:
    """
    Attributes:
        missing (list[str]):
        removed (list[BlocklistEntryResponse]):
    """

    missing: list[str]
    removed: list[BlocklistEntryResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.blocklist_entry_response import BlocklistEntryResponse  # noqa: PLC0415

        missing = self.missing

        removed = []
        for removed_item_data in self.removed:
            removed_item = removed_item_data.to_dict()
            removed.append(removed_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "missing": missing,
                "removed": removed,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.blocklist_entry_response import BlocklistEntryResponse  # noqa: PLC0415

        d = dict(src_dict)
        missing = cast(list[str], d.pop("missing"))

        removed = []
        _removed = d.pop("removed")
        for removed_item_data in _removed:
            removed_item = BlocklistEntryResponse.from_dict(removed_item_data)

            removed.append(removed_item)

        unblock_releases_response = cls(
            missing=missing,
            removed=removed,
        )

        unblock_releases_response.additional_properties = d
        return unblock_releases_response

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
