from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="QualityDefinitionResponse")


@_attrs_define
class QualityDefinitionResponse:
    """One quality the host knows how to rank, as the registry states it.

    Attributes:
        domain (str):
        id (str):
        modifier (str):
        name (str):
        resolutions (list[int]):
        source (str):
    """

    domain: str
    id: str
    modifier: str
    name: str
    resolutions: list[int]
    source: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        domain = self.domain

        id = self.id

        modifier = self.modifier

        name = self.name

        resolutions = self.resolutions

        source = self.source

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "domain": domain,
                "id": id,
                "modifier": modifier,
                "name": name,
                "resolutions": resolutions,
                "source": source,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        domain = d.pop("domain")

        id = d.pop("id")

        modifier = d.pop("modifier")

        name = d.pop("name")

        resolutions = cast(list[int], d.pop("resolutions"))

        source = d.pop("source")

        quality_definition_response = cls(
            domain=domain,
            id=id,
            modifier=modifier,
            name=name,
            resolutions=resolutions,
            source=source,
        )

        quality_definition_response.additional_properties = d
        return quality_definition_response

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
