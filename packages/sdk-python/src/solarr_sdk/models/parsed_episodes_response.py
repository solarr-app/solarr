from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="ParsedEpisodesResponse")


@_attrs_define
class ParsedEpisodesResponse:
    """The TV numbering a release name states, or nothing where it states none.

    The whole document is null on its parent when the name carries no TV
    structure at all, which is what makes a movie name distinguishable from a
    season pack whose numbers the parser failed to find. Inside it, an empty
    list means the name did not state that kind of number — the parser's own
    "not stated", not a zero.

        Attributes:
            absolute_numbers (list[int]):
            air_date (None | str):
            daily_part (int):
            is_full_season (bool):
            is_mini_series (bool):
            is_season_extra (bool):
            is_season_title (bool):
            is_special (bool):
            is_split_episode (bool):
            numbers (list[int]):
            season_part (int):
            seasons (list[int]):
            special_absolute_numbers (list[float]):
    """

    absolute_numbers: list[int]
    air_date: None | str
    daily_part: int
    is_full_season: bool
    is_mini_series: bool
    is_season_extra: bool
    is_season_title: bool
    is_special: bool
    is_split_episode: bool
    numbers: list[int]
    season_part: int
    seasons: list[int]
    special_absolute_numbers: list[float]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        absolute_numbers = self.absolute_numbers

        air_date: None | str
        air_date = self.air_date

        daily_part = self.daily_part

        is_full_season = self.is_full_season

        is_mini_series = self.is_mini_series

        is_season_extra = self.is_season_extra

        is_season_title = self.is_season_title

        is_special = self.is_special

        is_split_episode = self.is_split_episode

        numbers = self.numbers

        season_part = self.season_part

        seasons = self.seasons

        special_absolute_numbers = self.special_absolute_numbers

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "absolute_numbers": absolute_numbers,
                "air_date": air_date,
                "daily_part": daily_part,
                "is_full_season": is_full_season,
                "is_mini_series": is_mini_series,
                "is_season_extra": is_season_extra,
                "is_season_title": is_season_title,
                "is_special": is_special,
                "is_split_episode": is_split_episode,
                "numbers": numbers,
                "season_part": season_part,
                "seasons": seasons,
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

        is_full_season = d.pop("is_full_season")

        is_mini_series = d.pop("is_mini_series")

        is_season_extra = d.pop("is_season_extra")

        is_season_title = d.pop("is_season_title")

        is_special = d.pop("is_special")

        is_split_episode = d.pop("is_split_episode")

        numbers = cast(list[int], d.pop("numbers"))

        season_part = d.pop("season_part")

        seasons = cast(list[int], d.pop("seasons"))

        special_absolute_numbers = cast(list[float], d.pop("special_absolute_numbers"))

        parsed_episodes_response = cls(
            absolute_numbers=absolute_numbers,
            air_date=air_date,
            daily_part=daily_part,
            is_full_season=is_full_season,
            is_mini_series=is_mini_series,
            is_season_extra=is_season_extra,
            is_season_title=is_season_title,
            is_special=is_special,
            is_split_episode=is_split_episode,
            numbers=numbers,
            season_part=season_part,
            seasons=seasons,
            special_absolute_numbers=special_absolute_numbers,
        )

        parsed_episodes_response.additional_properties = d
        return parsed_episodes_response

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
