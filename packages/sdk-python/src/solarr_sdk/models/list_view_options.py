from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.list_view_options_facts_type_0_item import (
    ListViewOptionsFactsType0Item,
    check_list_view_options_facts_type_0_item,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ListViewOptions")


@_attrs_define
class ListViewOptions:
    """
    Attributes:
        facts (list[ListViewOptionsFactsType0Item] | None | Unset):
    """

    facts: list[ListViewOptionsFactsType0Item] | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        facts: list[str] | None | Unset
        if isinstance(self.facts, Unset):
            facts = UNSET
        elif isinstance(self.facts, list):
            facts = []
            for facts_type_0_item_data in self.facts:
                facts_type_0_item: str = facts_type_0_item_data
                facts.append(facts_type_0_item)

        else:
            facts = self.facts

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if facts is not UNSET:
            field_dict["facts"] = facts

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_facts(
            data: object,
        ) -> list[ListViewOptionsFactsType0Item] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                facts_type_0 = []
                _facts_type_0 = data
                for facts_type_0_item_data in _facts_type_0:
                    facts_type_0_item = check_list_view_options_facts_type_0_item(
                        facts_type_0_item_data
                    )

                    facts_type_0.append(facts_type_0_item)

                return facts_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[ListViewOptionsFactsType0Item] | None | Unset, data)

        facts = _parse_facts(d.pop("facts", UNSET))

        list_view_options = cls(
            facts=facts,
        )

        return list_view_options
