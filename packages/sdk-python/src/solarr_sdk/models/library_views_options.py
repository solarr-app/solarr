from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.list_view_options import ListViewOptions
    from ..models.poster_view_options import PosterViewOptions
    from ..models.table_view_options import TableViewOptions


T = TypeVar("T", bound="LibraryViewsOptions")


@_attrs_define
class LibraryViewsOptions:
    """Strict view options, as a whole document or as a merge patch of one.

    Attributes:
        list_ (ListViewOptions | None | Unset):
        poster (None | PosterViewOptions | Unset):
        table (None | TableViewOptions | Unset):
    """

    list_: ListViewOptions | None | Unset = UNSET
    poster: None | PosterViewOptions | Unset = UNSET
    table: None | TableViewOptions | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        from ..models.list_view_options import ListViewOptions  # noqa: PLC0415
        from ..models.poster_view_options import PosterViewOptions  # noqa: PLC0415
        from ..models.table_view_options import TableViewOptions  # noqa: PLC0415

        list_: dict[str, Any] | None | Unset
        if isinstance(self.list_, Unset):
            list_ = UNSET
        elif isinstance(self.list_, ListViewOptions):
            list_ = self.list_.to_dict()
        else:
            list_ = self.list_

        poster: dict[str, Any] | None | Unset
        if isinstance(self.poster, Unset):
            poster = UNSET
        elif isinstance(self.poster, PosterViewOptions):
            poster = self.poster.to_dict()
        else:
            poster = self.poster

        table: dict[str, Any] | None | Unset
        if isinstance(self.table, Unset):
            table = UNSET
        elif isinstance(self.table, TableViewOptions):
            table = self.table.to_dict()
        else:
            table = self.table

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if list_ is not UNSET:
            field_dict["list"] = list_
        if poster is not UNSET:
            field_dict["poster"] = poster
        if table is not UNSET:
            field_dict["table"] = table

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.list_view_options import ListViewOptions  # noqa: PLC0415
        from ..models.poster_view_options import PosterViewOptions  # noqa: PLC0415
        from ..models.table_view_options import TableViewOptions  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_list_(data: object) -> ListViewOptions | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                list_type_0 = ListViewOptions.from_dict(data)

                return list_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(ListViewOptions | None | Unset, data)

        list_ = _parse_list_(d.pop("list", UNSET))

        def _parse_poster(data: object) -> None | PosterViewOptions | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                poster_type_0 = PosterViewOptions.from_dict(data)

                return poster_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | PosterViewOptions | Unset, data)

        poster = _parse_poster(d.pop("poster", UNSET))

        def _parse_table(data: object) -> None | TableViewOptions | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                table_type_0 = TableViewOptions.from_dict(data)

                return table_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | TableViewOptions | Unset, data)

        table = _parse_table(d.pop("table", UNSET))

        library_views_options = cls(
            list_=list_,
            poster=poster,
            table=table,
        )

        return library_views_options
