from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="AddedTargetResponse")


@_attrs_define
class AddedTargetResponse:
    """What an add addressed, and whether this request is what created it.

    Attributes:
        created (bool):
        key (str):
        kind (str):
        owner (str):
        target (str):
    """

    created: bool
    key: str
    kind: str
    owner: str
    target: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        created = self.created

        key = self.key

        kind = self.kind

        owner = self.owner

        target = self.target

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "created": created,
                "key": key,
                "kind": kind,
                "owner": owner,
                "target": target,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        created = d.pop("created")

        key = d.pop("key")

        kind = d.pop("kind")

        owner = d.pop("owner")

        target = d.pop("target")

        added_target_response = cls(
            created=created,
            key=key,
            kind=kind,
            owner=owner,
            target=target,
        )

        added_target_response.additional_properties = d
        return added_target_response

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
