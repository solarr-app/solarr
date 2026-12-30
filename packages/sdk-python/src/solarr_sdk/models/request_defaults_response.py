from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.new_requester_response import NewRequesterResponse
    from ..models.request_variant_defaults_response import (
        RequestVariantDefaultsResponse,
    )


T = TypeVar("T", bound="RequestDefaultsResponse")


@_attrs_define
class RequestDefaultsResponse:
    """What titles requested of one media type are added with, and what a new
    requester starts with.

        Attributes:
            kind (str):
            new_requester (NewRequesterResponse): What an account that becomes a requester may ask for of one media type.
            profile_key (None | str):
            root_folder_key (None | str):
            set_up (bool):
            variants (list[RequestVariantDefaultsResponse]):
    """

    kind: str
    new_requester: NewRequesterResponse
    profile_key: None | str
    root_folder_key: None | str
    set_up: bool
    variants: list[RequestVariantDefaultsResponse]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.new_requester_response import NewRequesterResponse  # noqa: PLC0415
        from ..models.request_variant_defaults_response import (
            RequestVariantDefaultsResponse,  # noqa: PLC0415
        )

        kind = self.kind

        new_requester = self.new_requester.to_dict()

        profile_key: None | str
        profile_key = self.profile_key

        root_folder_key: None | str
        root_folder_key = self.root_folder_key

        set_up = self.set_up

        variants = []
        for variants_item_data in self.variants:
            variants_item = variants_item_data.to_dict()
            variants.append(variants_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "kind": kind,
                "new_requester": new_requester,
                "profile_key": profile_key,
                "root_folder_key": root_folder_key,
                "set_up": set_up,
                "variants": variants,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.new_requester_response import NewRequesterResponse  # noqa: PLC0415
        from ..models.request_variant_defaults_response import (
            RequestVariantDefaultsResponse,  # noqa: PLC0415
        )

        d = dict(src_dict)
        kind = d.pop("kind")

        new_requester = NewRequesterResponse.from_dict(d.pop("new_requester"))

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

        set_up = d.pop("set_up")

        variants = []
        _variants = d.pop("variants")
        for variants_item_data in _variants:
            variants_item = RequestVariantDefaultsResponse.from_dict(variants_item_data)

            variants.append(variants_item)

        request_defaults_response = cls(
            kind=kind,
            new_requester=new_requester,
            profile_key=profile_key,
            root_folder_key=root_folder_key,
            set_up=set_up,
            variants=variants,
        )

        request_defaults_response.additional_properties = d
        return request_defaults_response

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
