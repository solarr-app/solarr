from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="DefaultAllowanceBody")


@_attrs_define
class DefaultAllowanceBody:
    """Host-wide default request allowance for one media type.

    Attributes:
        allowed (bool):
        kind (str):
        weekly_limit (int | None | Unset):
    """

    allowed: bool
    kind: str
    weekly_limit: int | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        allowed = self.allowed

        kind = self.kind

        weekly_limit: int | None | Unset
        if isinstance(self.weekly_limit, Unset):
            weekly_limit = UNSET
        else:
            weekly_limit = self.weekly_limit

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "allowed": allowed,
                "kind": kind,
            }
        )
        if weekly_limit is not UNSET:
            field_dict["weekly_limit"] = weekly_limit

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        allowed = d.pop("allowed")

        kind = d.pop("kind")

        def _parse_weekly_limit(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        weekly_limit = _parse_weekly_limit(d.pop("weekly_limit", UNSET))

        default_allowance_body = cls(
            allowed=allowed,
            kind=kind,
            weekly_limit=weekly_limit,
        )

        return default_allowance_body
