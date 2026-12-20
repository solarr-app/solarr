from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.log_settings_response_level import (
    LogSettingsResponseLevel,
    check_log_settings_response_level,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.log_file_response import LogFileResponse


T = TypeVar("T", bound="LogSettingsResponse")


@_attrs_define
class LogSettingsResponse:
    """The saved log level and the log files present, current file first.

    ``files`` is empty on a host started without a log directory.

        Attributes:
            files (list[LogFileResponse]):
            level (LogSettingsResponseLevel):
    """

    files: list[LogFileResponse]
    level: LogSettingsResponseLevel
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.log_file_response import LogFileResponse  # noqa: PLC0415

        files = []
        for files_item_data in self.files:
            files_item = files_item_data.to_dict()
            files.append(files_item)

        level: str = self.level

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "files": files,
                "level": level,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.log_file_response import LogFileResponse  # noqa: PLC0415

        d = dict(src_dict)
        files = []
        _files = d.pop("files")
        for files_item_data in _files:
            files_item = LogFileResponse.from_dict(files_item_data)

            files.append(files_item)

        level = check_log_settings_response_level(d.pop("level"))

        log_settings_response = cls(
            files=files,
            level=level,
        )

        log_settings_response.additional_properties = d
        return log_settings_response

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
