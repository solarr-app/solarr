from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.naming_example_response import NamingExampleResponse
    from ..models.naming_preview_response_problems import NamingPreviewResponseProblems
    from ..models.naming_preview_response_values import NamingPreviewResponseValues


T = TypeVar("T", bound="NamingPreviewResponse")


@_attrs_define
class NamingPreviewResponse:
    """What saving would do: refusals per setting, or the sample destinations.

    ``examples`` is empty whenever ``problems`` is not, because a sample from a
    template the host would refuse is a destination nothing will ever write.

        Attributes:
            examples (list[NamingExampleResponse]):
            owner (str):
            problems (NamingPreviewResponseProblems):
            values (NamingPreviewResponseValues):
    """

    examples: list[NamingExampleResponse]
    owner: str
    problems: NamingPreviewResponseProblems
    values: NamingPreviewResponseValues
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.naming_example_response import NamingExampleResponse  # noqa: PLC0415
        from ..models.naming_preview_response_problems import (
            NamingPreviewResponseProblems,  # noqa: PLC0415
        )
        from ..models.naming_preview_response_values import NamingPreviewResponseValues  # noqa: PLC0415

        examples = []
        for examples_item_data in self.examples:
            examples_item = examples_item_data.to_dict()
            examples.append(examples_item)

        owner = self.owner

        problems = self.problems.to_dict()

        values = self.values.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "examples": examples,
                "owner": owner,
                "problems": problems,
                "values": values,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.naming_example_response import NamingExampleResponse  # noqa: PLC0415
        from ..models.naming_preview_response_problems import (
            NamingPreviewResponseProblems,  # noqa: PLC0415
        )
        from ..models.naming_preview_response_values import NamingPreviewResponseValues  # noqa: PLC0415

        d = dict(src_dict)
        examples = []
        _examples = d.pop("examples")
        for examples_item_data in _examples:
            examples_item = NamingExampleResponse.from_dict(examples_item_data)

            examples.append(examples_item)

        owner = d.pop("owner")

        problems = NamingPreviewResponseProblems.from_dict(d.pop("problems"))

        values = NamingPreviewResponseValues.from_dict(d.pop("values"))

        naming_preview_response = cls(
            examples=examples,
            owner=owner,
            problems=problems,
            values=values,
        )

        naming_preview_response.additional_properties = d
        return naming_preview_response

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
