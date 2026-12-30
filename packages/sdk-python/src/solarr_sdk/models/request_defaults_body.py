from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestDefaultsBody")


@_attrs_define
class RequestDefaultsBody:
    """Both choices of one media type; null clears the one it names.

    Attributes:
        kind (str):
        profile_key (None | str):
        root_folder_key (None | str):
    """

    kind: str
    profile_key: None | str
    root_folder_key: None | str

    def to_dict(self) -> dict[str, Any]:
        kind = self.kind

        profile_key: None | str
        profile_key = self.profile_key

        root_folder_key: None | str
        root_folder_key = self.root_folder_key

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "kind": kind,
                "profile_key": profile_key,
                "root_folder_key": root_folder_key,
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

        request_defaults_body = cls(
            kind=kind,
            profile_key=profile_key,
            root_folder_key=root_folder_key,
        )

        return request_defaults_body
