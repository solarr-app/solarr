from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.imported_format_response import ImportedFormatResponse


T = TypeVar("T", bound="CustomFormatImportResponse")


@_attrs_define
class CustomFormatImportResponse:
    """Every document's outcome, and the three counts a reader wants first.

    ``disabled`` is called out beside ``stored`` because it is the number that
    needs a person: those formats are in the library and are not scoring
    anything, and a reader who sees only "38 stored" would never learn that two
    of them are switched off.

        Attributes:
            disabled (int):
            formats (list[ImportedFormatResponse]):
            refused (int):
            stored (int):
    """

    disabled: int
    formats: list[ImportedFormatResponse]
    refused: int
    stored: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.imported_format_response import ImportedFormatResponse  # noqa: PLC0415

        disabled = self.disabled

        formats = []
        for formats_item_data in self.formats:
            formats_item = formats_item_data.to_dict()
            formats.append(formats_item)

        refused = self.refused

        stored = self.stored

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "disabled": disabled,
                "formats": formats,
                "refused": refused,
                "stored": stored,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.imported_format_response import ImportedFormatResponse  # noqa: PLC0415

        d = dict(src_dict)
        disabled = d.pop("disabled")

        formats = []
        _formats = d.pop("formats")
        for formats_item_data in _formats:
            formats_item = ImportedFormatResponse.from_dict(formats_item_data)

            formats.append(formats_item)

        refused = d.pop("refused")

        stored = d.pop("stored")

        custom_format_import_response = cls(
            disabled=disabled,
            formats=formats,
            refused=refused,
            stored=stored,
        )

        custom_format_import_response.additional_properties = d
        return custom_format_import_response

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
