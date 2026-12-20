from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="DuplicateTransferResponse")


@_attrs_define
class DuplicateTransferResponse:
    """Acquisitions that hold the same client transfer, and the one that keeps it.

    Attributes:
        canonical (str):
        client (str):
        duplicates (list[str]):
        handle (str):
    """

    canonical: str
    client: str
    duplicates: list[str]
    handle: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        canonical = self.canonical

        client = self.client

        duplicates = self.duplicates

        handle = self.handle

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "canonical": canonical,
                "client": client,
                "duplicates": duplicates,
                "handle": handle,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        canonical = d.pop("canonical")

        client = d.pop("client")

        duplicates = cast(list[str], d.pop("duplicates"))

        handle = d.pop("handle")

        duplicate_transfer_response = cls(
            canonical=canonical,
            client=client,
            duplicates=duplicates,
            handle=handle,
        )

        duplicate_transfer_response.additional_properties = d
        return duplicate_transfer_response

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
