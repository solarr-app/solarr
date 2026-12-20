from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.file_removal_outcome_response_status import (
    FileRemovalOutcomeResponseStatus,
    check_file_removal_outcome_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="FileRemovalOutcomeResponse")


@_attrs_define
class FileRemovalOutcomeResponse:
    """What happened to one managed file and its durable record.

    Attributes:
        item (str):
        path (str):
        record_removed (bool):
        removed (bool):
        status (FileRemovalOutcomeResponseStatus):
        error (None | str | Unset):
    """

    item: str
    path: str
    record_removed: bool
    removed: bool
    status: FileRemovalOutcomeResponseStatus
    error: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        item = self.item

        path = self.path

        record_removed = self.record_removed

        removed = self.removed

        status: str = self.status

        error: None | str | Unset
        if isinstance(self.error, Unset):
            error = UNSET
        else:
            error = self.error

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "item": item,
                "path": path,
                "record_removed": record_removed,
                "removed": removed,
                "status": status,
            }
        )
        if error is not UNSET:
            field_dict["error"] = error

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        item = d.pop("item")

        path = d.pop("path")

        record_removed = d.pop("record_removed")

        removed = d.pop("removed")

        status = check_file_removal_outcome_response_status(d.pop("status"))

        def _parse_error(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        error = _parse_error(d.pop("error", UNSET))

        file_removal_outcome_response = cls(
            item=item,
            path=path,
            record_removed=record_removed,
            removed=removed,
            status=status,
            error=error,
        )

        file_removal_outcome_response.additional_properties = d
        return file_removal_outcome_response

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
