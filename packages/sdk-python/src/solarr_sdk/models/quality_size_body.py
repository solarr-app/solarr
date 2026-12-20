from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="QualitySizeBody")


@_attrs_define
class QualitySizeBody:
    """One media kind's limit for one quality, in MB per minute (ADR-0048).

    Attributes:
        definition (str):
        kind (str):
        minimum (float):
        maximum (float | None | Unset):
        preferred (float | None | Unset):
    """

    definition: str
    kind: str
    minimum: float
    maximum: float | None | Unset = UNSET
    preferred: float | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        definition = self.definition

        kind = self.kind

        minimum = self.minimum

        maximum: float | None | Unset
        if isinstance(self.maximum, Unset):
            maximum = UNSET
        else:
            maximum = self.maximum

        preferred: float | None | Unset
        if isinstance(self.preferred, Unset):
            preferred = UNSET
        else:
            preferred = self.preferred

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "definition": definition,
                "kind": kind,
                "minimum": minimum,
            }
        )
        if maximum is not UNSET:
            field_dict["maximum"] = maximum
        if preferred is not UNSET:
            field_dict["preferred"] = preferred

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        definition = d.pop("definition")

        kind = d.pop("kind")

        minimum = d.pop("minimum")

        def _parse_maximum(data: object) -> float | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(float | None | Unset, data)

        maximum = _parse_maximum(d.pop("maximum", UNSET))

        def _parse_preferred(data: object) -> float | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(float | None | Unset, data)

        preferred = _parse_preferred(d.pop("preferred", UNSET))

        quality_size_body = cls(
            definition=definition,
            kind=kind,
            minimum=minimum,
            maximum=maximum,
            preferred=preferred,
        )

        quality_size_body.additional_properties = d
        return quality_size_body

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
