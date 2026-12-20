from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="BlockReleasesBody")


@_attrs_define
class BlockReleasesBody:
    """Block the releases of the selected acquisitions (ADR-0046 Decision 6).

    Every follow-up is its own opt-in: ``remove`` clears each queue entry and
    cancels its transfer, ``delete_data`` (only with ``remove``) also deletes
    the downloaded data, and ``search`` starts a search operation for exactly
    that acquisition's target and items. Omitted, a block changes nothing but
    the blocklist.

        Attributes:
            acquisitions (list[str]):
            category (str | Unset):  Default: ''.
            delete_data (bool | Unset):  Default: False.
            reason (str | Unset):  Default: ''.
            remove (bool | Unset):  Default: False.
            search (bool | Unset):  Default: False.
    """

    acquisitions: list[str]
    category: str | Unset = ""
    delete_data: bool | Unset = False
    reason: str | Unset = ""
    remove: bool | Unset = False
    search: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        acquisitions = self.acquisitions

        category = self.category

        delete_data = self.delete_data

        reason = self.reason

        remove = self.remove

        search = self.search

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisitions": acquisitions,
            }
        )
        if category is not UNSET:
            field_dict["category"] = category
        if delete_data is not UNSET:
            field_dict["delete_data"] = delete_data
        if reason is not UNSET:
            field_dict["reason"] = reason
        if remove is not UNSET:
            field_dict["remove"] = remove
        if search is not UNSET:
            field_dict["search"] = search

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        acquisitions = cast(list[str], d.pop("acquisitions"))

        category = d.pop("category", UNSET)

        delete_data = d.pop("delete_data", UNSET)

        reason = d.pop("reason", UNSET)

        remove = d.pop("remove", UNSET)

        search = d.pop("search", UNSET)

        block_releases_body = cls(
            acquisitions=acquisitions,
            category=category,
            delete_data=delete_data,
            reason=reason,
            remove=remove,
            search=search,
        )

        block_releases_body.additional_properties = d
        return block_releases_body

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
