from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="DefaultLibraryViewsResponse")


@_attrs_define
class DefaultLibraryViewsResponse:
    """Default Library layout fields for one media kind.

    Attributes:
        list_facts (list[str]):
        poster_facts (list[str]):
        table_columns (list[str]):
    """

    list_facts: list[str]
    poster_facts: list[str]
    table_columns: list[str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        list_facts = self.list_facts

        poster_facts = self.poster_facts

        table_columns = self.table_columns

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "list_facts": list_facts,
                "poster_facts": poster_facts,
                "table_columns": table_columns,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        list_facts = cast(list[str], d.pop("list_facts"))

        poster_facts = cast(list[str], d.pop("poster_facts"))

        table_columns = cast(list[str], d.pop("table_columns"))

        default_library_views_response = cls(
            list_facts=list_facts,
            poster_facts=poster_facts,
            table_columns=table_columns,
        )

        default_library_views_response.additional_properties = d
        return default_library_views_response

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
