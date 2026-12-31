from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="QuickConnectPollBody")


@_attrs_define
class QuickConnectPollBody:
    """
    Attributes:
        challenge_id (str):
    """

    challenge_id: str

    def to_dict(self) -> dict[str, Any]:
        challenge_id = self.challenge_id

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "challenge_id": challenge_id,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        challenge_id = d.pop("challenge_id")

        quick_connect_poll_body = cls(
            challenge_id=challenge_id,
        )

        return quick_connect_poll_body
