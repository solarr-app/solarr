from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestAllowanceResponse")


@_attrs_define
class RequestAllowanceResponse:
    """
    Attributes:
        allowed (bool):
        kind (str):
        weekly_limit (int | None):
        inherited (bool | Unset):  Default: False.
    """

    allowed: bool
    kind: str
    weekly_limit: int | None
    inherited: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        allowed = self.allowed

        kind = self.kind

        weekly_limit: int | None
        weekly_limit = self.weekly_limit

        inherited = self.inherited

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "allowed": allowed,
                "kind": kind,
                "weekly_limit": weekly_limit,
            }
        )
        if inherited is not UNSET:
            field_dict["inherited"] = inherited

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        allowed = d.pop("allowed")

        kind = d.pop("kind")

        def _parse_weekly_limit(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        weekly_limit = _parse_weekly_limit(d.pop("weekly_limit"))

        inherited = d.pop("inherited", UNSET)

        request_allowance_response = cls(
            allowed=allowed,
            kind=kind,
            weekly_limit=weekly_limit,
            inherited=inherited,
        )

        request_allowance_response.additional_properties = d
        return request_allowance_response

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
