from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="QualitySizeResponse")


@_attrs_define
class QualitySizeResponse:
    """One media kind's effective size limit for one quality (ADR-0048).

    In MB (1024 × 1024 bytes) per minute of runtime. ``maximum`` null, or 0,
    is unlimited; a minimum of 0 with no maximum is a disabled limit.
    ``configured`` is false while the row still holds upstream's default:
    true means a stored row exists, even one equal to the default.
    ``default_minimum``/``default_maximum``/``default_preferred`` are that
    captured default, what a reset answers again. ``preferred`` is the size
    accepted releases are ranked towards; null prefers the largest.

        Attributes:
            configured (bool):
            default_maximum (float | None):
            default_minimum (float):
            default_preferred (float | None):
            definition (str):
            kind (str):
            maximum (float | None):
            minimum (float):
            preferred (float | None):
    """

    configured: bool
    default_maximum: float | None
    default_minimum: float
    default_preferred: float | None
    definition: str
    kind: str
    maximum: float | None
    minimum: float
    preferred: float | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        configured = self.configured

        default_maximum: float | None
        default_maximum = self.default_maximum

        default_minimum = self.default_minimum

        default_preferred: float | None
        default_preferred = self.default_preferred

        definition = self.definition

        kind = self.kind

        maximum: float | None
        maximum = self.maximum

        minimum = self.minimum

        preferred: float | None
        preferred = self.preferred

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "configured": configured,
                "default_maximum": default_maximum,
                "default_minimum": default_minimum,
                "default_preferred": default_preferred,
                "definition": definition,
                "kind": kind,
                "maximum": maximum,
                "minimum": minimum,
                "preferred": preferred,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        configured = d.pop("configured")

        def _parse_default_maximum(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        default_maximum = _parse_default_maximum(d.pop("default_maximum"))

        default_minimum = d.pop("default_minimum")

        def _parse_default_preferred(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        default_preferred = _parse_default_preferred(d.pop("default_preferred"))

        definition = d.pop("definition")

        kind = d.pop("kind")

        def _parse_maximum(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        maximum = _parse_maximum(d.pop("maximum"))

        minimum = d.pop("minimum")

        def _parse_preferred(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        preferred = _parse_preferred(d.pop("preferred"))

        quality_size_response = cls(
            configured=configured,
            default_maximum=default_maximum,
            default_minimum=default_minimum,
            default_preferred=default_preferred,
            definition=definition,
            kind=kind,
            maximum=maximum,
            minimum=minimum,
            preferred=preferred,
        )

        quality_size_response.additional_properties = d
        return quality_size_response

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
