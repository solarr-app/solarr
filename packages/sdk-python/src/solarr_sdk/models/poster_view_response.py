from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.poster_view_response_facts_type_0_item import (
    PosterViewResponseFactsType0Item,
    check_poster_view_response_facts_type_0_item,
)
from ..models.poster_view_response_size_type_0 import (
    PosterViewResponseSizeType0,
    check_poster_view_response_size_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="PosterViewResponse")


@_attrs_define
class PosterViewResponse:
    """
    Attributes:
        facts (list[PosterViewResponseFactsType0Item] | None):
        size (None | PosterViewResponseSizeType0):
    """

    facts: list[PosterViewResponseFactsType0Item] | None
    size: None | PosterViewResponseSizeType0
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

        size: None | str
        if isinstance(self.size, str):
            size = self.size
        else:
            size = self.size

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "facts": facts,
                "size": size,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_facts(data: object) -> list[PosterViewResponseFactsType0Item] | None:
            if data is None:
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                facts_type_0 = []
                _facts_type_0 = data
                for facts_type_0_item_data in _facts_type_0:
                    facts_type_0_item = check_poster_view_response_facts_type_0_item(
                        facts_type_0_item_data
                    )

                    facts_type_0.append(facts_type_0_item)

                return facts_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[PosterViewResponseFactsType0Item] | None, data)

        facts = _parse_facts(d.pop("facts"))

        def _parse_size(data: object) -> None | PosterViewResponseSizeType0:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                size_type_0 = check_poster_view_response_size_type_0(data)

                return size_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | PosterViewResponseSizeType0, data)

        size = _parse_size(d.pop("size"))

        poster_view_response = cls(
            facts=facts,
            size=size,
        )

        poster_view_response.additional_properties = d
        return poster_view_response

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
