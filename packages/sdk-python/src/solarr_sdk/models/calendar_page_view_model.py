from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.calendar_page_view_model_days_type_0 import (
    CalendarPageViewModelDaysType0,
    check_calendar_page_view_model_days_type_0,
)
from ..models.calendar_page_view_model_view_type_0 import (
    CalendarPageViewModelViewType0,
    check_calendar_page_view_model_view_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="CalendarPageViewModel")


@_attrs_define
class CalendarPageViewModel:
    """
    Attributes:
        days (CalendarPageViewModelDaysType0 | None | Unset):
        kind (None | str | Unset):
        monitored (bool | None | Unset):
        view (CalendarPageViewModelViewType0 | None | Unset):
    """

    days: CalendarPageViewModelDaysType0 | None | Unset = UNSET
    kind: None | str | Unset = UNSET
    monitored: bool | None | Unset = UNSET
    view: CalendarPageViewModelViewType0 | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        days: int | None | Unset
        if isinstance(self.days, Unset):
            days = UNSET
        elif isinstance(self.days, int):
            days = self.days
        else:
            days = self.days

        kind: None | str | Unset
        if isinstance(self.kind, Unset):
            kind = UNSET
        else:
            kind = self.kind

        monitored: bool | None | Unset
        if isinstance(self.monitored, Unset):
            monitored = UNSET
        else:
            monitored = self.monitored

        view: None | str | Unset
        if isinstance(self.view, Unset):
            view = UNSET
        elif isinstance(self.view, str):
            view = self.view
        else:
            view = self.view

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if days is not UNSET:
            field_dict["days"] = days
        if kind is not UNSET:
            field_dict["kind"] = kind
        if monitored is not UNSET:
            field_dict["monitored"] = monitored
        if view is not UNSET:
            field_dict["view"] = view

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_days(data: object) -> CalendarPageViewModelDaysType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, int):
                    raise TypeError()
                days_type_0 = check_calendar_page_view_model_days_type_0(data)

                return days_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CalendarPageViewModelDaysType0 | None | Unset, data)

        days = _parse_days(d.pop("days", UNSET))

        def _parse_kind(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        kind = _parse_kind(d.pop("kind", UNSET))

        def _parse_monitored(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        monitored = _parse_monitored(d.pop("monitored", UNSET))

        def _parse_view(data: object) -> CalendarPageViewModelViewType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                view_type_0 = check_calendar_page_view_model_view_type_0(data)

                return view_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(CalendarPageViewModelViewType0 | None | Unset, data)

        view = _parse_view(d.pop("view", UNSET))

        calendar_page_view_model = cls(
            days=days,
            kind=kind,
            monitored=monitored,
            view=view,
        )

        return calendar_page_view_model
