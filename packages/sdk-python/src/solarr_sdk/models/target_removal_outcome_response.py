from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.file_removal_outcome_response import FileRemovalOutcomeResponse


T = TypeVar("T", bound="TargetRemovalOutcomeResponse")


@_attrs_define
class TargetRemovalOutcomeResponse:
    """One target removal and every managed-file outcome within it.

    Attributes:
        files (list[FileRemovalOutcomeResponse]):
        key (str):
        owner (str):
        removed (bool):
        target (str):
        error (None | str | Unset):
    """

    files: list[FileRemovalOutcomeResponse]
    key: str
    owner: str
    removed: bool
    target: str
    error: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.file_removal_outcome_response import FileRemovalOutcomeResponse  # noqa: PLC0415

        files = []
        for files_item_data in self.files:
            files_item = files_item_data.to_dict()
            files.append(files_item)

        key = self.key

        owner = self.owner

        removed = self.removed

        target = self.target

        error: None | str | Unset
        if isinstance(self.error, Unset):
            error = UNSET
        else:
            error = self.error

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "files": files,
                "key": key,
                "owner": owner,
                "removed": removed,
                "target": target,
            }
        )
        if error is not UNSET:
            field_dict["error"] = error

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.file_removal_outcome_response import FileRemovalOutcomeResponse  # noqa: PLC0415

        d = dict(src_dict)
        files = []
        _files = d.pop("files")
        for files_item_data in _files:
            files_item = FileRemovalOutcomeResponse.from_dict(files_item_data)

            files.append(files_item)

        key = d.pop("key")

        owner = d.pop("owner")

        removed = d.pop("removed")

        target = d.pop("target")

        def _parse_error(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        error = _parse_error(d.pop("error", UNSET))

        target_removal_outcome_response = cls(
            files=files,
            key=key,
            owner=owner,
            removed=removed,
            target=target,
            error=error,
        )

        target_removal_outcome_response.additional_properties = d
        return target_removal_outcome_response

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
