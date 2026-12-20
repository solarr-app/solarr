from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="EpisodeBody")


@_attrs_define
class EpisodeBody:
    """
    Attributes:
        key (str):
        number (int):
        season (int):
        absolute_numbers (list[int] | Unset):
        air_date (datetime.date | None | Unset):
        daily_part (int | Unset):  Default: 0.
        monitored (bool | None | Unset):
        special_absolute_numbers (list[float] | Unset):
    """

    key: str
    number: int
    season: int
    absolute_numbers: list[int] | Unset = UNSET
    air_date: datetime.date | None | Unset = UNSET
    daily_part: int | Unset = 0
    monitored: bool | None | Unset = UNSET
    special_absolute_numbers: list[float] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        key = self.key

        number = self.number

        season = self.season

        absolute_numbers: list[int] | Unset = UNSET
        if not isinstance(self.absolute_numbers, Unset):
            absolute_numbers = self.absolute_numbers

        air_date: None | str | Unset
        if isinstance(self.air_date, Unset):
            air_date = UNSET
        elif isinstance(self.air_date, datetime.date):
            air_date = self.air_date.isoformat()
        else:
            air_date = self.air_date

        daily_part = self.daily_part

        monitored: bool | None | Unset
        if isinstance(self.monitored, Unset):
            monitored = UNSET
        else:
            monitored = self.monitored

        special_absolute_numbers: list[float] | Unset = UNSET
        if not isinstance(self.special_absolute_numbers, Unset):
            special_absolute_numbers = self.special_absolute_numbers

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "key": key,
                "number": number,
                "season": season,
            }
        )
        if absolute_numbers is not UNSET:
            field_dict["absolute_numbers"] = absolute_numbers
        if air_date is not UNSET:
            field_dict["air_date"] = air_date
        if daily_part is not UNSET:
            field_dict["daily_part"] = daily_part
        if monitored is not UNSET:
            field_dict["monitored"] = monitored
        if special_absolute_numbers is not UNSET:
            field_dict["special_absolute_numbers"] = special_absolute_numbers

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        key = d.pop("key")

        number = d.pop("number")

        season = d.pop("season")

        absolute_numbers = cast(list[int], d.pop("absolute_numbers", UNSET))

        def _parse_air_date(data: object) -> datetime.date | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                air_date_type_0 = datetime.date.fromisoformat(data)

                return air_date_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.date | None | Unset, data)

        air_date = _parse_air_date(d.pop("air_date", UNSET))

        daily_part = d.pop("daily_part", UNSET)

        def _parse_monitored(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        monitored = _parse_monitored(d.pop("monitored", UNSET))

        special_absolute_numbers = cast(
            list[float], d.pop("special_absolute_numbers", UNSET)
        )

        episode_body = cls(
            key=key,
            number=number,
            season=season,
            absolute_numbers=absolute_numbers,
            air_date=air_date,
            daily_part=daily_part,
            monitored=monitored,
            special_absolute_numbers=special_absolute_numbers,
        )

        episode_body.additional_properties = d
        return episode_body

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
