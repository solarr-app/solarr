from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.manual_import_result_response_status import (
    ManualImportResultResponseStatus,
    check_manual_import_result_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ManualImportResultResponse")


@_attrs_define
class ManualImportResultResponse:
    """One reviewed file's import outcome.

    Attributes:
        destination (None | str):
        destinations (list[str]):
        item_keys (list[str]):
        message (str):
        path (str):
        status (ManualImportResultResponseStatus):
        target (str):
    """

    destination: None | str
    destinations: list[str]
    item_keys: list[str]
    message: str
    path: str
    status: ManualImportResultResponseStatus
    target: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        destination: None | str
        destination = self.destination

        destinations = self.destinations

        item_keys = self.item_keys

        message = self.message

        path = self.path

        status: str = self.status

        target = self.target

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "destination": destination,
                "destinations": destinations,
                "item_keys": item_keys,
                "message": message,
                "path": path,
                "status": status,
                "target": target,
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

        destinations = cast(list[str], d.pop("destinations"))

        item_keys = cast(list[str], d.pop("item_keys"))

        message = d.pop("message")

        path = d.pop("path")

        status = check_manual_import_result_response_status(d.pop("status"))

        target = d.pop("target")

        manual_import_result_response = cls(
            destination=destination,
            destinations=destinations,
            item_keys=item_keys,
            message=message,
            path=path,
            status=status,
            target=target,
        )

        manual_import_result_response.additional_properties = d
        return manual_import_result_response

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
