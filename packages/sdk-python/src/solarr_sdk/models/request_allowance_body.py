from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestAllowanceBody")


@_attrs_define
class RequestAllowanceBody:
    """Whether a requester may ask for one media type, and how many in seven days.

    Attributes:
        allowed (bool):
        kind (str):
        weekly_limit (int | None | Unset):
    """

    allowed: bool
    kind: str
    weekly_limit: int | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        allowed = self.allowed

        kind = self.kind

        weekly_limit: int | None | Unset
        if isinstance(self.weekly_limit, Unset):
            weekly_limit = UNSET
        else:
            weekly_limit = self.weekly_limit

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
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

        request_allowance_body = cls(
            allowed=allowed,
            kind=kind,
            weekly_limit=weekly_limit,
        )

        request_allowance_body.additional_properties = d
        return request_allowance_body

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
