from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="QuickConnectStartBody")


@_attrs_define
class QuickConnectStartBody:
    """
    Attributes:
        server_key (str):
    """

    server_key: str

    def to_dict(self) -> dict[str, Any]:
        server_key = self.server_key

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "server_key": server_key,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        server_key = d.pop("server_key")

        quick_connect_start_body = cls(
            server_key=server_key,
        )

        return quick_connect_start_body
