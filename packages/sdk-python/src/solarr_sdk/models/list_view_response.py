from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.list_view_response_facts_type_0_item import (
    ListViewResponseFactsType0Item,
    check_list_view_response_facts_type_0_item,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ListViewResponse")


@_attrs_define
class ListViewResponse:
    """
    Attributes:
        facts (list[ListViewResponseFactsType0Item] | None):
    """

    facts: list[ListViewResponseFactsType0Item] | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        facts: list[str] | None
        if isinstance(self.facts, list):
            facts = []
            for facts_type_0_item_data in self.facts:
                facts_type_0_item: str = facts_type_0_item_data
                facts.append(facts_type_0_item)

        else:
            facts = self.facts

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "facts": facts,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_facts(data: object) -> list[ListViewResponseFactsType0Item] | None:
            if data is None:
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                facts_type_0 = []
                _facts_type_0 = data
                for facts_type_0_item_data in _facts_type_0:
                    facts_type_0_item = check_list_view_response_facts_type_0_item(
                        facts_type_0_item_data
                    )

                    facts_type_0.append(facts_type_0_item)

                return facts_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[ListViewResponseFactsType0Item] | None, data)

        facts = _parse_facts(d.pop("facts"))

        list_view_response = cls(
            facts=facts,
        )

        list_view_response.additional_properties = d
        return list_view_response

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
