from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="LibraryFieldResponse")


@_attrs_define
class LibraryFieldResponse:
    """One Library field of the host's catalog.

    ``id`` names the field in ``sort`` and in saved view options; ``format``
    says how its value is written (``text``, ``year``, ``kind``, ``count``,
    ``flag``, ``bytes``, ``date``, ``instant``, ``rating``, ``path``). A field
    is offered as a sort only when ``sortable``: the host then orders the whole
    library by it before paging. ``descending_first`` is the direction a fresh
    sort on the field starts from.

        Attributes:
            descending_first (bool):
            filterable (bool):
            format_ (str):
            id (str):
            sortable (bool):
    """

    descending_first: bool
    filterable: bool
    format_: str
    id: str
    sortable: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        descending_first = self.descending_first

        filterable = self.filterable

        format_ = self.format_

        id = self.id

        sortable = self.sortable

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "descending_first": descending_first,
                "filterable": filterable,
                "format": format_,
                "id": id,
                "sortable": sortable,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        descending_first = d.pop("descending_first")

        filterable = d.pop("filterable")

        format_ = d.pop("format")

        id = d.pop("id")

        sortable = d.pop("sortable")

        library_field_response = cls(
            descending_first=descending_first,
            filterable=filterable,
            format_=format_,
            id=id,
            sortable=sortable,
        )

        library_field_response.additional_properties = d
        return library_field_response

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
