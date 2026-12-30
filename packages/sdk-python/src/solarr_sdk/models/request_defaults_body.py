from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestDefaultsBody")


@_attrs_define
class RequestDefaultsBody:
    """Both choices of one media type, or of one variant of it; null clears the
    one it names.

        Attributes:
            kind (str):
            profile_key (None | str):
            root_folder_key (None | str):
            variant (None | str | Unset):
    """

    kind: str
    profile_key: None | str
    root_folder_key: None | str
    variant: None | str | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        kind = self.kind

        profile_key: None | str
        profile_key = self.profile_key

        root_folder_key: None | str
        root_folder_key = self.root_folder_key

        variant: None | str | Unset
        if isinstance(self.variant, Unset):
            variant = UNSET
        else:
            variant = self.variant

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "kind": kind,
                "profile_key": profile_key,
                "root_folder_key": root_folder_key,
            }
        )
        if variant is not UNSET:
            field_dict["variant"] = variant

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

        def _parse_variant(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        variant = _parse_variant(d.pop("variant", UNSET))

        request_defaults_body = cls(
            kind=kind,
            profile_key=profile_key,
            root_folder_key=root_folder_key,
            variant=variant,
        )

        return request_defaults_body
