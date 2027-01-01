from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.library_views_response import LibraryViewsResponse


T = TypeVar("T", bound="LibraryPreferencesResponseViewsByKind")


@_attrs_define
class LibraryPreferencesResponseViewsByKind:
    additional_properties: dict[str, LibraryViewsResponse] = _attrs_field(
        init=False, factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        from ..models.library_views_response import LibraryViewsResponse  # noqa: PLC0415

        field_dict: dict[str, Any] = {}
        for prop_name, prop in self.additional_properties.items():
            field_dict[prop_name] = prop.to_dict()

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.library_views_response import LibraryViewsResponse  # noqa: PLC0415

        d = dict(src_dict)
        library_preferences_response_views_by_kind = cls()

        additional_properties = {}
        for prop_name, prop_dict in d.items():
            additional_property = LibraryViewsResponse.from_dict(prop_dict)

            additional_properties[prop_name] = additional_property

        library_preferences_response_views_by_kind.additional_properties = (
            additional_properties
        )
        return library_preferences_response_views_by_kind

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> LibraryViewsResponse:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: LibraryViewsResponse) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
