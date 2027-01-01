from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="LibraryFieldResponse")


@_attrs_define
class LibraryFieldResponse:
    """One Library field of the host's catalog.

    ``id`` names the field in ``sort`` and in saved view options; ``format``
    says how its value is written (``text``, ``year``, ``kind``, ``count``,
    ``flag``, ``bytes``, ``date``, ``instant``, ``rating``, ``path``,
    ``duration``). A field is offered as a sort only when ``sortable``: the
    host then orders the whole library by it before paging.
    ``descending_first`` is the direction a fresh sort on the field starts
    from. ``media_kinds`` lists the presentation kinds the field applies to, or
    null when it applies to all kinds.

        Attributes:
            descending_first (bool):
            filterable (bool):
            format_ (str):
            id (str):
            media_kinds (list[str] | None):
            sortable (bool):
    """

    descending_first: bool
    filterable: bool
    format_: str
    id: str
    media_kinds: list[str] | None
    sortable: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        descending_first = self.descending_first

        filterable = self.filterable

        format_ = self.format_

        id = self.id

        media_kinds: list[str] | None
        if isinstance(self.media_kinds, list):
            media_kinds = self.media_kinds

        else:
            media_kinds = self.media_kinds

        sortable = self.sortable

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "descending_first": descending_first,
                "filterable": filterable,
                "format": format_,
                "id": id,
                "media_kinds": media_kinds,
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

        def _parse_media_kinds(data: object) -> list[str] | None:
            if data is None:
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                media_kinds_type_0 = cast(list[str], data)

                return media_kinds_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[str] | None, data)

        media_kinds = _parse_media_kinds(d.pop("media_kinds"))

        sortable = d.pop("sortable")

        library_field_response = cls(
            descending_first=descending_first,
            filterable=filterable,
            format_=format_,
            id=id,
            media_kinds=media_kinds,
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
