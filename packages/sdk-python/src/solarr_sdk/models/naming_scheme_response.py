from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.naming_example_response import NamingExampleResponse
    from ..models.naming_field_response import NamingFieldResponse


T = TypeVar("T", bound="NamingSchemeResponse")


@_attrs_define
class NamingSchemeResponse:
    """One library owner's naming settings and the destinations they produce.

    Attributes:
        examples (list[NamingExampleResponse]):
        fields (list[NamingFieldResponse]):
        owner (str):
    """

    examples: list[NamingExampleResponse]
    fields: list[NamingFieldResponse]
    owner: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.naming_example_response import NamingExampleResponse  # noqa: PLC0415
        from ..models.naming_field_response import NamingFieldResponse  # noqa: PLC0415

        examples = []
        for examples_item_data in self.examples:
            examples_item = examples_item_data.to_dict()
            examples.append(examples_item)

        fields = []
        for fields_item_data in self.fields:
            fields_item = fields_item_data.to_dict()
            fields.append(fields_item)

        owner = self.owner

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "examples": examples,
                "fields": fields,
                "owner": owner,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.naming_example_response import NamingExampleResponse  # noqa: PLC0415
        from ..models.naming_field_response import NamingFieldResponse  # noqa: PLC0415

        d = dict(src_dict)
        examples = []
        _examples = d.pop("examples")
        for examples_item_data in _examples:
            examples_item = NamingExampleResponse.from_dict(examples_item_data)

            examples.append(examples_item)

        fields = []
        _fields = d.pop("fields")
        for fields_item_data in _fields:
            fields_item = NamingFieldResponse.from_dict(fields_item_data)

            fields.append(fields_item)

        owner = d.pop("owner")

        naming_scheme_response = cls(
            examples=examples,
            fields=fields,
            owner=owner,
        )

        naming_scheme_response.additional_properties = d
        return naming_scheme_response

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
