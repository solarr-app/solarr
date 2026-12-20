from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.translated_format_response import TranslatedFormatResponse


T = TypeVar("T", bound="CustomFormatTranslationResponse")


@_attrs_define
class CustomFormatTranslationResponse:
    """Every document's projected outcome. Nothing here has been written.

    The preview exists so a person can see what a guide costs before it costs
    them. A route that stored as it translated would have spent the decision by
    the time it reported, which is the one thing this answer is for.

        Attributes:
            formats (list[TranslatedFormatResponse]):
    """

    formats: list[TranslatedFormatResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.translated_format_response import TranslatedFormatResponse  # noqa: PLC0415

        formats = []
        for formats_item_data in self.formats:
            formats_item = formats_item_data.to_dict()
            formats.append(formats_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "formats": formats,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.translated_format_response import TranslatedFormatResponse  # noqa: PLC0415

        d = dict(src_dict)
        formats = []
        _formats = d.pop("formats")
        for formats_item_data in _formats:
            formats_item = TranslatedFormatResponse.from_dict(formats_item_data)

            formats.append(formats_item)

        custom_format_translation_response = cls(
            formats=formats,
        )

        custom_format_translation_response.additional_properties = d
        return custom_format_translation_response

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
