from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="ExternalSignInSettingsBody")


@_attrs_define
class ExternalSignInSettingsBody:
    """
    Attributes:
        auto_create (bool):
    """

    auto_create: bool

    def to_dict(self) -> dict[str, Any]:
        auto_create = self.auto_create

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "auto_create": auto_create,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        auto_create = d.pop("auto_create")

        external_sign_in_settings_body = cls(
            auto_create=auto_create,
        )

        return external_sign_in_settings_body
