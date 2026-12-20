from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.history_page_view_model_page_size_type_0 import (
    HistoryPageViewModelPageSizeType0,
    check_history_page_view_model_page_size_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="HistoryPageViewModel")


@_attrs_define
class HistoryPageViewModel:
    """
    Attributes:
        event (None | str | Unset):
        page_size (HistoryPageViewModelPageSizeType0 | None | Unset):
    """

    event: None | str | Unset = UNSET
    page_size: HistoryPageViewModelPageSizeType0 | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        event: None | str | Unset
        if isinstance(self.event, Unset):
            event = UNSET
        else:
            event = self.event

        page_size: int | None | Unset
        if isinstance(self.page_size, Unset):
            page_size = UNSET
        elif isinstance(self.page_size, int):
            page_size = self.page_size
        else:
            page_size = self.page_size

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if event is not UNSET:
            field_dict["event"] = event
        if page_size is not UNSET:
            field_dict["page_size"] = page_size

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_event(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        event = _parse_event(d.pop("event", UNSET))

        def _parse_page_size(
            data: object,
        ) -> HistoryPageViewModelPageSizeType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, int):
                    raise TypeError()
                page_size_type_0 = check_history_page_view_model_page_size_type_0(data)

                return page_size_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(HistoryPageViewModelPageSizeType0 | None | Unset, data)

        page_size = _parse_page_size(d.pop("page_size", UNSET))

        history_page_view_model = cls(
            event=event,
            page_size=page_size,
        )

        return history_page_view_model
