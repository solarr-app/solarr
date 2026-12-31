from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="LinkUserBody")


@_attrs_define
class LinkUserBody:
    """
    Attributes:
        external_user_id (str):
        server_key (str):
    """

    external_user_id: str
    server_key: str

    def to_dict(self) -> dict[str, Any]:
        external_user_id = self.external_user_id

        server_key = self.server_key

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "external_user_id": external_user_id,
                "server_key": server_key,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        external_user_id = d.pop("external_user_id")

        server_key = d.pop("server_key")

        link_user_body = cls(
            external_user_id=external_user_id,
            server_key=server_key,
        )

        return link_user_body
