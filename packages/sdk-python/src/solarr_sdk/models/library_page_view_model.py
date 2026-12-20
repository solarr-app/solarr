from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.library_page_view_model_sort_type_0 import (
    LibraryPageViewModelSortType0,
    check_library_page_view_model_sort_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="LibraryPageViewModel")


@_attrs_define
class LibraryPageViewModel:
    """
    Attributes:
        cutoff_unmet (bool | None | Unset):
        descending (bool | None | Unset):
        kind (None | str | Unset):
        missing_only (bool | None | Unset):
        monitored (bool | None | Unset):
        sort (LibraryPageViewModelSortType0 | None | Unset):
    """

    cutoff_unmet: bool | None | Unset = UNSET
    descending: bool | None | Unset = UNSET
    kind: None | str | Unset = UNSET
    missing_only: bool | None | Unset = UNSET
    monitored: bool | None | Unset = UNSET
    sort: LibraryPageViewModelSortType0 | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        cutoff_unmet: bool | None | Unset
        if isinstance(self.cutoff_unmet, Unset):
            cutoff_unmet = UNSET
        else:
            cutoff_unmet = self.cutoff_unmet

        descending: bool | None | Unset
        if isinstance(self.descending, Unset):
            descending = UNSET
        else:
            descending = self.descending

        kind: None | str | Unset
        if isinstance(self.kind, Unset):
            kind = UNSET
        else:
            kind = self.kind

        missing_only: bool | None | Unset
        if isinstance(self.missing_only, Unset):
            missing_only = UNSET
        else:
            missing_only = self.missing_only

        monitored: bool | None | Unset
        if isinstance(self.monitored, Unset):
            monitored = UNSET
        else:
            monitored = self.monitored

        sort: None | str | Unset
        if isinstance(self.sort, Unset):
            sort = UNSET
        elif isinstance(self.sort, str):
            sort = self.sort
        else:
            sort = self.sort

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if cutoff_unmet is not UNSET:
            field_dict["cutoff_unmet"] = cutoff_unmet
        if descending is not UNSET:
            field_dict["descending"] = descending
        if kind is not UNSET:
            field_dict["kind"] = kind
        if missing_only is not UNSET:
            field_dict["missing_only"] = missing_only
        if monitored is not UNSET:
            field_dict["monitored"] = monitored
        if sort is not UNSET:
            field_dict["sort"] = sort

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_cutoff_unmet(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        cutoff_unmet = _parse_cutoff_unmet(d.pop("cutoff_unmet", UNSET))

        def _parse_descending(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        descending = _parse_descending(d.pop("descending", UNSET))

        def _parse_kind(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        kind = _parse_kind(d.pop("kind", UNSET))

        def _parse_missing_only(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        missing_only = _parse_missing_only(d.pop("missing_only", UNSET))

        def _parse_monitored(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        monitored = _parse_monitored(d.pop("monitored", UNSET))

        def _parse_sort(data: object) -> LibraryPageViewModelSortType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                sort_type_0 = check_library_page_view_model_sort_type_0(data)

                return sort_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(LibraryPageViewModelSortType0 | None | Unset, data)

        sort = _parse_sort(d.pop("sort", UNSET))

        library_page_view_model = cls(
            cutoff_unmet=cutoff_unmet,
            descending=descending,
            kind=kind,
            missing_only=missing_only,
            monitored=monitored,
            sort=sort,
        )

        return library_page_view_model
