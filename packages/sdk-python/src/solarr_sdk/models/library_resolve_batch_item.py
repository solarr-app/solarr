from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="LibraryResolveBatchItem")


@_attrs_define
class LibraryResolveBatchItem:
    """One external identifier to match locally against the library.

    Attributes:
        kind (str):
        namespace (str):
        value (str):
    """

    kind: str
    namespace: str
    value: str

    def to_dict(self) -> dict[str, Any]:
        kind = self.kind

        namespace = self.namespace

        value = self.value

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "kind": kind,
                "namespace": namespace,
                "value": value,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        kind = d.pop("kind")

        namespace = d.pop("namespace")

        value = d.pop("value")

        library_resolve_batch_item = cls(
            kind=kind,
            namespace=namespace,
            value=value,
        )

        return library_resolve_batch_item
