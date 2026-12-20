from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.title_removed_response_kind import (
    TitleRemovedResponseKind,
    check_title_removed_response_kind,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="TitleRemovedResponse")


@_attrs_define
class TitleRemovedResponse:
    """A movie or series record this request removed.

    Attributes:
        key (str):
        kind (TitleRemovedResponseKind):
        removed (bool):
    """

    key: str
    kind: TitleRemovedResponseKind
    removed: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        key = self.key

        kind: str = self.kind

        removed = self.removed

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "key": key,
                "kind": kind,
                "removed": removed,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        key = d.pop("key")

        kind = check_title_removed_response_kind(d.pop("kind"))

        removed = d.pop("removed")

        title_removed_response = cls(
            key=key,
            kind=kind,
            removed=removed,
        )

        title_removed_response.additional_properties = d
        return title_removed_response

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
