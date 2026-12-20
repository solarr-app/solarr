from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.specification_verdict_response_parameters import (
        SpecificationVerdictResponseParameters,
    )


T = TypeVar("T", bound="SpecificationVerdictResponse")


@_attrs_define
class SpecificationVerdictResponse:
    """One test inside a tested format, with what it said about the release.

    Attributes:
        kind (str):
        label (str):
        matched (bool):
        negate (bool):
        parameters (SpecificationVerdictResponseParameters):
        required (bool):
    """

    kind: str
    label: str
    matched: bool
    negate: bool
    parameters: SpecificationVerdictResponseParameters
    required: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.specification_verdict_response_parameters import (
            SpecificationVerdictResponseParameters,  # noqa: PLC0415
        )

        kind = self.kind

        label = self.label

        matched = self.matched

        negate = self.negate

        parameters = self.parameters.to_dict()

        required = self.required

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "kind": kind,
                "label": label,
                "matched": matched,
                "negate": negate,
                "parameters": parameters,
                "required": required,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.specification_verdict_response_parameters import (
            SpecificationVerdictResponseParameters,  # noqa: PLC0415
        )

        d = dict(src_dict)
        kind = d.pop("kind")

        label = d.pop("label")

        matched = d.pop("matched")

        negate = d.pop("negate")

        parameters = SpecificationVerdictResponseParameters.from_dict(
            d.pop("parameters")
        )

        required = d.pop("required")

        specification_verdict_response = cls(
            kind=kind,
            label=label,
            matched=matched,
            negate=negate,
            parameters=parameters,
            required=required,
        )

        specification_verdict_response.additional_properties = d
        return specification_verdict_response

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
