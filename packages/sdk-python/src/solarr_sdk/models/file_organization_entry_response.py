from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.file_organization_entry_response_status import (
    FileOrganizationEntryResponseStatus,
    check_file_organization_entry_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="FileOrganizationEntryResponse")


@_attrs_define
class FileOrganizationEntryResponse:
    """
    Attributes:
        destination (None | str):
        id (str):
        item_keys (list[str]):
        item_labels (list[str]):
        message (str):
        source (str):
        status (FileOrganizationEntryResponseStatus):
    """

    destination: None | str
    id: str
    item_keys: list[str]
    item_labels: list[str]
    message: str
    source: str
    status: FileOrganizationEntryResponseStatus
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        destination: None | str
        destination = self.destination

        id = self.id

        item_keys = self.item_keys

        item_labels = self.item_labels

        message = self.message

        source = self.source

        status: str = self.status

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "destination": destination,
                "id": id,
                "item_keys": item_keys,
                "item_labels": item_labels,
                "message": message,
                "source": source,
                "status": status,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_destination(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        destination = _parse_destination(d.pop("destination"))

        id = d.pop("id")

        item_keys = cast(list[str], d.pop("item_keys"))

        item_labels = cast(list[str], d.pop("item_labels"))

        message = d.pop("message")

        source = d.pop("source")

        status = check_file_organization_entry_response_status(d.pop("status"))

        file_organization_entry_response = cls(
            destination=destination,
            id=id,
            item_keys=item_keys,
            item_labels=item_labels,
            message=message,
            source=source,
            status=status,
        )

        file_organization_entry_response.additional_properties = d
        return file_organization_entry_response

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
