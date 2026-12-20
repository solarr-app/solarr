from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.list_view_response import ListViewResponse
    from ..models.poster_view_response import PosterViewResponse
    from ..models.table_view_response import TableViewResponse


T = TypeVar("T", bound="LibraryViewsResponse")


@_attrs_define
class LibraryViewsResponse:
    """Each Library layout's view options.

    Attributes:
        list_ (ListViewResponse):
        poster (PosterViewResponse):
        table (TableViewResponse):
    """

    list_: ListViewResponse
    poster: PosterViewResponse
    table: TableViewResponse
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.list_view_response import ListViewResponse  # noqa: PLC0415
        from ..models.poster_view_response import PosterViewResponse  # noqa: PLC0415
        from ..models.table_view_response import TableViewResponse  # noqa: PLC0415

        list_ = self.list_.to_dict()

        poster = self.poster.to_dict()

        table = self.table.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "list": list_,
                "poster": poster,
                "table": table,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.list_view_response import ListViewResponse  # noqa: PLC0415
        from ..models.poster_view_response import PosterViewResponse  # noqa: PLC0415
        from ..models.table_view_response import TableViewResponse  # noqa: PLC0415

        d = dict(src_dict)
        list_ = ListViewResponse.from_dict(d.pop("list"))

        poster = PosterViewResponse.from_dict(d.pop("poster"))

        table = TableViewResponse.from_dict(d.pop("table"))

        library_views_response = cls(
            list_=list_,
            poster=poster,
            table=table,
        )

        library_views_response.additional_properties = d
        return library_views_response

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
