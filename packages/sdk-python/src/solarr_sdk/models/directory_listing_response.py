from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.directory_entry_response import DirectoryEntryResponse


T = TypeVar("T", bound="DirectoryListingResponse")


@_attrs_define
class DirectoryListingResponse:
    """A bounded read-only view used by the root-folder path chooser.

    Attributes:
        directories (list[DirectoryEntryResponse]):
        parent (None | str):
        path (str):
        truncated (bool):
        writable (bool):
    """

    directories: list[DirectoryEntryResponse]
    parent: None | str
    path: str
    truncated: bool
    writable: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.directory_entry_response import DirectoryEntryResponse  # noqa: PLC0415

        directories = []
        for directories_item_data in self.directories:
            directories_item = directories_item_data.to_dict()
            directories.append(directories_item)

        parent: None | str
        parent = self.parent

        path = self.path

        truncated = self.truncated

        writable = self.writable

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "directories": directories,
                "parent": parent,
                "path": path,
                "truncated": truncated,
                "writable": writable,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.directory_entry_response import DirectoryEntryResponse  # noqa: PLC0415

        d = dict(src_dict)
        directories = []
        _directories = d.pop("directories")
        for directories_item_data in _directories:
            directories_item = DirectoryEntryResponse.from_dict(directories_item_data)

            directories.append(directories_item)

        def _parse_parent(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        parent = _parse_parent(d.pop("parent"))

        path = d.pop("path")

        truncated = d.pop("truncated")

        writable = d.pop("writable")

        directory_listing_response = cls(
            directories=directories,
            parent=parent,
            path=path,
            truncated=truncated,
            writable=writable,
        )

        directory_listing_response.additional_properties = d
        return directory_listing_response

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
