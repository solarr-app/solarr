from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestDefaultsResponse")


@_attrs_define
class RequestDefaultsResponse:
    """What titles requested of one media type are added with.

    Attributes:
        kind (str):
        profile_key (None | str):
        root_folder_key (None | str):
        set_up (bool):
    """

    kind: str
    profile_key: None | str
    root_folder_key: None | str
    set_up: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        kind = self.kind

        profile_key: None | str
        profile_key = self.profile_key

        root_folder_key: None | str
        root_folder_key = self.root_folder_key

        set_up = self.set_up

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "kind": kind,
                "profile_key": profile_key,
                "root_folder_key": root_folder_key,
                "set_up": set_up,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        kind = d.pop("kind")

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

        request_defaults_response = cls(
            kind=kind,
            profile_key=profile_key,
            root_folder_key=root_folder_key,
            set_up=set_up,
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
