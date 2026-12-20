from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="CleanupScanBody")


@_attrs_define
class CleanupScanBody:
    """
    Attributes:
        instance_key (str):
        age_days (int | Unset):  Default: 60.
    """

    instance_key: str
    age_days: int | Unset = 60
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        instance_key = self.instance_key

        age_days = self.age_days

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "instance_key": instance_key,
            }
        )
        if age_days is not UNSET:
            field_dict["age_days"] = age_days

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        instance_key = d.pop("instance_key")

        age_days = d.pop("age_days", UNSET)

        cleanup_scan_body = cls(
            instance_key=instance_key,
            age_days=age_days,
        )

        cleanup_scan_body.additional_properties = d
        return cleanup_scan_body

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
