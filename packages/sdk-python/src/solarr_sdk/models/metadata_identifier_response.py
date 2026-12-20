from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="MetadataIdentifierResponse")


@_attrs_define
class MetadataIdentifierResponse:
    """One external id, namespaced by the catalogue that issued it.

    Namespace and value travel apart and unparsed. ``tmdb:1234`` is a string a
    client would have to split on a separator this host never promised, and the
    namespaces are open: a provider this host has never heard of contributes
    ids the same way the builtins do.

        Attributes:
            namespace (str):
            value (str):
    """

    namespace: str
    value: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        namespace = self.namespace

        value = self.value

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "namespace": namespace,
                "value": value,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        namespace = d.pop("namespace")

        value = d.pop("value")

        metadata_identifier_response = cls(
            namespace=namespace,
            value=value,
        )

        metadata_identifier_response.additional_properties = d
        return metadata_identifier_response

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
