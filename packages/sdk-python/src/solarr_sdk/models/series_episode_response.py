from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="SeriesEpisodeResponse")


@_attrs_define
class SeriesEpisodeResponse:
    """One episode of a series and whether the host wants a file for it.

    ``monitored`` is null for an episode the host holds no flag for.

        Attributes:
            absolute_numbers (list[int]):
            air_date (None | str):
            daily_part (int):
            key (str):
            monitored (bool | None):
            number (int):
            season (int):
            special_absolute_numbers (list[float]):
    """

    absolute_numbers: list[int]
    air_date: None | str
    daily_part: int
    key: str
    monitored: bool | None
    number: int
    season: int
    special_absolute_numbers: list[float]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        absolute_numbers = self.absolute_numbers

        air_date: None | str
        air_date = self.air_date

        daily_part = self.daily_part

        key = self.key

        monitored: bool | None
        monitored = self.monitored

        number = self.number

        season = self.season

        special_absolute_numbers = self.special_absolute_numbers

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "absolute_numbers": absolute_numbers,
                "air_date": air_date,
                "daily_part": daily_part,
                "key": key,
                "monitored": monitored,
                "number": number,
                "season": season,
                "special_absolute_numbers": special_absolute_numbers,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        absolute_numbers = cast(list[int], d.pop("absolute_numbers"))

        def _parse_air_date(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        air_date = _parse_air_date(d.pop("air_date"))

        daily_part = d.pop("daily_part")

        key = d.pop("key")

        def _parse_monitored(data: object) -> bool | None:
            if data is None:
                return data
            return cast(bool | None, data)

        monitored = _parse_monitored(d.pop("monitored"))

        number = d.pop("number")

        season = d.pop("season")

        special_absolute_numbers = cast(list[float], d.pop("special_absolute_numbers"))

        series_episode_response = cls(
            absolute_numbers=absolute_numbers,
            air_date=air_date,
            daily_part=daily_part,
            key=key,
            monitored=monitored,
            number=number,
            season=season,
            special_absolute_numbers=special_absolute_numbers,
        )

        series_episode_response.additional_properties = d
        return series_episode_response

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
