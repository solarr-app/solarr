from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.poster_view_options_facts_type_0_item import (
    PosterViewOptionsFactsType0Item,
    check_poster_view_options_facts_type_0_item,
)
from ..models.poster_view_options_size_type_0 import (
    PosterViewOptionsSizeType0,
    check_poster_view_options_size_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="PosterViewOptions")


@_attrs_define
class PosterViewOptions:
    """
    Attributes:
        facts (list[PosterViewOptionsFactsType0Item] | None | Unset):
        size (None | PosterViewOptionsSizeType0 | Unset):
    """

    facts: list[PosterViewOptionsFactsType0Item] | None | Unset = UNSET
    size: None | PosterViewOptionsSizeType0 | Unset = UNSET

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

        size: None | str | Unset
        if isinstance(self.size, Unset):
            size = UNSET
        elif isinstance(self.size, str):
            size = self.size
        else:
            size = self.size

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if facts is not UNSET:
            field_dict["facts"] = facts
        if size is not UNSET:
            field_dict["size"] = size

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_facts(
            data: object,
        ) -> list[PosterViewOptionsFactsType0Item] | None | Unset:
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
                    facts_type_0_item = check_poster_view_options_facts_type_0_item(
                        facts_type_0_item_data
                    )

                    facts_type_0.append(facts_type_0_item)

                return facts_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[PosterViewOptionsFactsType0Item] | None | Unset, data)

        facts = _parse_facts(d.pop("facts", UNSET))

        def _parse_size(data: object) -> None | PosterViewOptionsSizeType0 | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                size_type_0 = check_poster_view_options_size_type_0(data)

                return size_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | PosterViewOptionsSizeType0 | Unset, data)

        size = _parse_size(d.pop("size", UNSET))

        poster_view_options = cls(
            facts=facts,
            size=size,
        )

        return poster_view_options
