from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.manual_import_file_response import ManualImportFileResponse


T = TypeVar("T", bound="ManualImportScanResponse")


@_attrs_define
class ManualImportScanResponse:
    """
    Attributes:
        files (list[ManualImportFileResponse]):
        folder (str):
        truncated (bool):
    """

    files: list[ManualImportFileResponse]
    folder: str
    truncated: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.manual_import_file_response import ManualImportFileResponse  # noqa: PLC0415

        files = []
        for files_item_data in self.files:
            files_item = files_item_data.to_dict()
            files.append(files_item)

        folder = self.folder

        truncated = self.truncated

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "files": files,
                "folder": folder,
                "truncated": truncated,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.manual_import_file_response import ManualImportFileResponse  # noqa: PLC0415

        d = dict(src_dict)
        files = []
        _files = d.pop("files")
        for files_item_data in _files:
            files_item = ManualImportFileResponse.from_dict(files_item_data)

            files.append(files_item)

        folder = d.pop("folder")

        truncated = d.pop("truncated")

        manual_import_scan_response = cls(
            files=files,
            folder=folder,
            truncated=truncated,
        )

        manual_import_scan_response.additional_properties = d
        return manual_import_scan_response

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
