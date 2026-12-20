from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.display_preferences_model_date_style_type_0 import (
    DisplayPreferencesModelDateStyleType0,
    check_display_preferences_model_date_style_type_0,
)
from ..models.display_preferences_model_first_day_of_week_type_0 import (
    DisplayPreferencesModelFirstDayOfWeekType0,
    check_display_preferences_model_first_day_of_week_type_0,
)
from ..models.display_preferences_model_hour_cycle_type_0 import (
    DisplayPreferencesModelHourCycleType0,
    check_display_preferences_model_hour_cycle_type_0,
)
from ..models.display_preferences_model_long_date_style_type_0 import (
    DisplayPreferencesModelLongDateStyleType0,
    check_display_preferences_model_long_date_style_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="DisplayPreferencesModel")


@_attrs_define
class DisplayPreferencesModel:
    """How dates and weeks are drawn everywhere.

    Attributes:
        date_style (DisplayPreferencesModelDateStyleType0 | None | Unset):
        first_day_of_week (DisplayPreferencesModelFirstDayOfWeekType0 | None | Unset):
        hour_cycle (DisplayPreferencesModelHourCycleType0 | None | Unset):
        long_date_style (DisplayPreferencesModelLongDateStyleType0 | None | Unset):
        relative_dates (bool | None | Unset):
    """

    date_style: DisplayPreferencesModelDateStyleType0 | None | Unset = UNSET
    first_day_of_week: DisplayPreferencesModelFirstDayOfWeekType0 | None | Unset = UNSET
    hour_cycle: DisplayPreferencesModelHourCycleType0 | None | Unset = UNSET
    long_date_style: DisplayPreferencesModelLongDateStyleType0 | None | Unset = UNSET
    relative_dates: bool | None | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        date_style: None | str | Unset
        if isinstance(self.date_style, Unset):
            date_style = UNSET
        elif isinstance(self.date_style, str):
            date_style = self.date_style
        else:
            date_style = self.date_style

        first_day_of_week: int | None | Unset
        if isinstance(self.first_day_of_week, Unset):
            first_day_of_week = UNSET
        elif isinstance(self.first_day_of_week, int):
            first_day_of_week = self.first_day_of_week
        else:
            first_day_of_week = self.first_day_of_week

        hour_cycle: None | str | Unset
        if isinstance(self.hour_cycle, Unset):
            hour_cycle = UNSET
        elif isinstance(self.hour_cycle, str):
            hour_cycle = self.hour_cycle
        else:
            hour_cycle = self.hour_cycle

        long_date_style: None | str | Unset
        if isinstance(self.long_date_style, Unset):
            long_date_style = UNSET
        elif isinstance(self.long_date_style, str):
            long_date_style = self.long_date_style
        else:
            long_date_style = self.long_date_style

        relative_dates: bool | None | Unset
        if isinstance(self.relative_dates, Unset):
            relative_dates = UNSET
        else:
            relative_dates = self.relative_dates

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if date_style is not UNSET:
            field_dict["date_style"] = date_style
        if first_day_of_week is not UNSET:
            field_dict["first_day_of_week"] = first_day_of_week
        if hour_cycle is not UNSET:
            field_dict["hour_cycle"] = hour_cycle
        if long_date_style is not UNSET:
            field_dict["long_date_style"] = long_date_style
        if relative_dates is not UNSET:
            field_dict["relative_dates"] = relative_dates

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_date_style(
            data: object,
        ) -> DisplayPreferencesModelDateStyleType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                date_style_type_0 = check_display_preferences_model_date_style_type_0(
                    data
                )

                return date_style_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(DisplayPreferencesModelDateStyleType0 | None | Unset, data)

        date_style = _parse_date_style(d.pop("date_style", UNSET))

        def _parse_first_day_of_week(
            data: object,
        ) -> DisplayPreferencesModelFirstDayOfWeekType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, int):
                    raise TypeError()
                first_day_of_week_type_0 = (
                    check_display_preferences_model_first_day_of_week_type_0(data)
                )

                return first_day_of_week_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(DisplayPreferencesModelFirstDayOfWeekType0 | None | Unset, data)

        first_day_of_week = _parse_first_day_of_week(d.pop("first_day_of_week", UNSET))

        def _parse_hour_cycle(
            data: object,
        ) -> DisplayPreferencesModelHourCycleType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                hour_cycle_type_0 = check_display_preferences_model_hour_cycle_type_0(
                    data
                )

                return hour_cycle_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(DisplayPreferencesModelHourCycleType0 | None | Unset, data)

        hour_cycle = _parse_hour_cycle(d.pop("hour_cycle", UNSET))

        def _parse_long_date_style(
            data: object,
        ) -> DisplayPreferencesModelLongDateStyleType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                long_date_style_type_0 = (
                    check_display_preferences_model_long_date_style_type_0(data)
                )

                return long_date_style_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(DisplayPreferencesModelLongDateStyleType0 | None | Unset, data)

        long_date_style = _parse_long_date_style(d.pop("long_date_style", UNSET))

        def _parse_relative_dates(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        relative_dates = _parse_relative_dates(d.pop("relative_dates", UNSET))

        display_preferences_model = cls(
            date_style=date_style,
            first_day_of_week=first_day_of_week,
            hour_cycle=hour_cycle,
            long_date_style=long_date_style,
            relative_dates=relative_dates,
        )

        return display_preferences_model
