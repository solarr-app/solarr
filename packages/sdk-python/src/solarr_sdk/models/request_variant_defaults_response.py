from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestVariantDefaultsResponse")


@_attrs_define
class RequestVariantDefaultsResponse:
    """The folder and profile of one variant of a media type, as saved; null
    takes the type's own.

        Attributes:
            profile_key (None | str):
            root_folder_key (None | str):
            variant (str):
    """

    profile_key: None | str
    root_folder_key: None | str
    variant: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        profile_key: None | str
        profile_key = self.profile_key

        root_folder_key: None | str
        root_folder_key = self.root_folder_key

        variant = self.variant

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "profile_key": profile_key,
                "root_folder_key": root_folder_key,
                "variant": variant,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_profile_key(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        profile_key = _parse_profile_key(d.pop("profile_key"))

        def _parse_root_folder_key(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        root_folder_key = _parse_root_folder_key(d.pop("root_folder_key"))

        variant = d.pop("variant")

        request_variant_defaults_response = cls(
            profile_key=profile_key,
            root_folder_key=root_folder_key,
            variant=variant,
        )

        request_variant_defaults_response.additional_properties = d
        return request_variant_defaults_response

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
