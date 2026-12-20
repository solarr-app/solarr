from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="SeriesTitleResponse")


@_attrs_define
class SeriesTitleResponse:
    """Another title a series goes by, optionally naming one of its seasons.

    Attributes:
        scene_season (int | None):
        season (int | None):
        title (str):
    """

    scene_season: int | None
    season: int | None
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        scene_season: int | None
        scene_season = self.scene_season

        season: int | None
        season = self.season

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "scene_season": scene_season,
                "season": season,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_scene_season(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        scene_season = _parse_scene_season(d.pop("scene_season"))

        def _parse_season(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        season = _parse_season(d.pop("season"))

        title = d.pop("title")

        series_title_response = cls(
            scene_season=scene_season,
            season=season,
            title=title,
        )

        series_title_response.additional_properties = d
        return series_title_response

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
