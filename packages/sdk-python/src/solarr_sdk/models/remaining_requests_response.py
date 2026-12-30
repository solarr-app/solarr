from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RemainingRequestsResponse")


@_attrs_define
class RemainingRequestsResponse:
    """
    Attributes:
        kind (str):
        left (int | None):
        set_up (bool):
        weekly_limit (int | None):
    """

    kind: str
    left: int | None
    set_up: bool
    weekly_limit: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        kind = self.kind

        left: int | None
        left = self.left

        set_up = self.set_up

        weekly_limit: int | None
        weekly_limit = self.weekly_limit

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "kind": kind,
                "left": left,
                "set_up": set_up,
                "weekly_limit": weekly_limit,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        kind = d.pop("kind")

        def _parse_left(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        left = _parse_left(d.pop("left"))

        set_up = d.pop("set_up")

        def _parse_weekly_limit(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        weekly_limit = _parse_weekly_limit(d.pop("weekly_limit"))

        remaining_requests_response = cls(
            kind=kind,
            left=left,
            set_up=set_up,
            weekly_limit=weekly_limit,
        )

        remaining_requests_response.additional_properties = d
        return remaining_requests_response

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
