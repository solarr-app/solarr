from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.wanted_page_view_model_page_size_type_0 import (
    WantedPageViewModelPageSizeType0,
    check_wanted_page_view_model_page_size_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="WantedPageViewModel")


@_attrs_define
class WantedPageViewModel:
    """
    Attributes:
        cutoff_unmet (bool | None | Unset):
        kind (None | str | Unset):
        missing_only (bool | None | Unset):
        page_size (None | Unset | WantedPageViewModelPageSizeType0):
    """

    cutoff_unmet: bool | None | Unset = UNSET
    kind: None | str | Unset = UNSET
    missing_only: bool | None | Unset = UNSET
    page_size: None | Unset | WantedPageViewModelPageSizeType0 = UNSET

    def to_dict(self) -> dict[str, Any]:
        cutoff_unmet: bool | None | Unset
        if isinstance(self.cutoff_unmet, Unset):
            cutoff_unmet = UNSET
        else:
            cutoff_unmet = self.cutoff_unmet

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

        page_size: int | None | Unset
        if isinstance(self.page_size, Unset):
            page_size = UNSET
        elif isinstance(self.page_size, int):
            page_size = self.page_size
        else:
            page_size = self.page_size

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if cutoff_unmet is not UNSET:
            field_dict["cutoff_unmet"] = cutoff_unmet
        if kind is not UNSET:
            field_dict["kind"] = kind
        if missing_only is not UNSET:
            field_dict["missing_only"] = missing_only
        if page_size is not UNSET:
            field_dict["page_size"] = page_size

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

        def _parse_page_size(
            data: object,
        ) -> None | Unset | WantedPageViewModelPageSizeType0:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, int):
                    raise TypeError()
                page_size_type_0 = check_wanted_page_view_model_page_size_type_0(data)

                return page_size_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | Unset | WantedPageViewModelPageSizeType0, data)

        page_size = _parse_page_size(d.pop("page_size", UNSET))

        wanted_page_view_model = cls(
            cutoff_unmet=cutoff_unmet,
            kind=kind,
            missing_only=missing_only,
            page_size=page_size,
        )

        return wanted_page_view_model
