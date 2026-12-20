from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.specification_body_parameters import SpecificationBodyParameters


T = TypeVar("T", bound="SpecificationBody")


@_attrs_define
class SpecificationBody:
    """
    Attributes:
        kind (str):
        parameters (SpecificationBodyParameters):
        label (str | Unset):  Default: ''.
        negate (bool | Unset):  Default: False.
        required (bool | Unset):  Default: False.
    """

    kind: str
    parameters: SpecificationBodyParameters
    label: str | Unset = ""
    negate: bool | Unset = False
    required: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.specification_body_parameters import SpecificationBodyParameters  # noqa: PLC0415

        kind = self.kind

        parameters = self.parameters.to_dict()

        label = self.label

        negate = self.negate

        required = self.required

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "kind": kind,
                "parameters": parameters,
            }
        )
        if label is not UNSET:
            field_dict["label"] = label
        if negate is not UNSET:
            field_dict["negate"] = negate
        if required is not UNSET:
            field_dict["required"] = required

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.specification_body_parameters import SpecificationBodyParameters  # noqa: PLC0415

        d = dict(src_dict)
        kind = d.pop("kind")

        parameters = SpecificationBodyParameters.from_dict(d.pop("parameters"))

        label = d.pop("label", UNSET)

        negate = d.pop("negate", UNSET)

        required = d.pop("required", UNSET)

        specification_body = cls(
            kind=kind,
            parameters=parameters,
            label=label,
            negate=negate,
            required=required,
        )

        specification_body.additional_properties = d
        return specification_body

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
