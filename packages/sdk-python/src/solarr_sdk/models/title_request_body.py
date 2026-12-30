from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="TitleRequestBody")


@_attrs_define
class TitleRequestBody:
    """One title to ask for, by a source's id; ``parts`` for a divided one.

    Attributes:
        kind (str):
        namespace (str):
        value (str):
        parts (list[str] | Unset):
    """

    kind: str
    namespace: str
    value: str
    parts: list[str] | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        kind = self.kind

        namespace = self.namespace

        value = self.value

        parts: list[str] | Unset = UNSET
        if not isinstance(self.parts, Unset):
            parts = self.parts

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "kind": kind,
                "namespace": namespace,
                "value": value,
            }
        )
        if parts is not UNSET:
            field_dict["parts"] = parts

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        kind = d.pop("kind")

        namespace = d.pop("namespace")

        value = d.pop("value")

        parts = cast(list[str], d.pop("parts", UNSET))

        title_request_body = cls(
            kind=kind,
            namespace=namespace,
            value=value,
            parts=parts,
        )

        return title_request_body
