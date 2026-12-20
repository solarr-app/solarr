from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.naming_scheme_response import NamingSchemeResponse


T = TypeVar("T", bound="NamingSettingsResponse")


@_attrs_define
class NamingSettingsResponse:
    """
    Attributes:
        schemes (list[NamingSchemeResponse]):
    """

    schemes: list[NamingSchemeResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.naming_scheme_response import NamingSchemeResponse  # noqa: PLC0415

        schemes = []
        for schemes_item_data in self.schemes:
            schemes_item = schemes_item_data.to_dict()
            schemes.append(schemes_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "schemes": schemes,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.naming_scheme_response import NamingSchemeResponse  # noqa: PLC0415

        d = dict(src_dict)
        schemes = []
        _schemes = d.pop("schemes")
        for schemes_item_data in _schemes:
            schemes_item = NamingSchemeResponse.from_dict(schemes_item_data)

            schemes.append(schemes_item)

        naming_settings_response = cls(
            schemes=schemes,
        )

        naming_settings_response.additional_properties = d
        return naming_settings_response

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
