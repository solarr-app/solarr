from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.scene_number_response_source import (
    SceneNumberResponseSource,
    check_scene_number_response_source,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="SceneNumberResponse")


@_attrs_define
class SceneNumberResponse:
    """How release names number one episode where they differ from TVDB.

    Attributes:
        absolute (int | None):
        episode (str):
        number (int | None):
        season (int | None):
        source (SceneNumberResponseSource | Unset):  Default: 'manual'.
        unverified (bool | Unset):  Default: False.
    """

    absolute: int | None
    episode: str
    number: int | None
    season: int | None
    source: SceneNumberResponseSource | Unset = "manual"
    unverified: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        absolute: int | None
        absolute = self.absolute

        episode = self.episode

        number: int | None
        number = self.number

        season: int | None
        season = self.season

        source: str | Unset = UNSET
        if not isinstance(self.source, Unset):
            source = self.source

        unverified = self.unverified

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "absolute": absolute,
                "episode": episode,
                "number": number,
                "season": season,
            }
        )
        if source is not UNSET:
            field_dict["source"] = source
        if unverified is not UNSET:
            field_dict["unverified"] = unverified

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_absolute(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        absolute = _parse_absolute(d.pop("absolute"))

        episode = d.pop("episode")

        def _parse_number(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        number = _parse_number(d.pop("number"))

        def _parse_season(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        season = _parse_season(d.pop("season"))

        _source = d.pop("source", UNSET)
        source: SceneNumberResponseSource | Unset
        if isinstance(_source, Unset):
            source = UNSET
        else:
            source = check_scene_number_response_source(_source)

        unverified = d.pop("unverified", UNSET)

        scene_number_response = cls(
            absolute=absolute,
            episode=episode,
            number=number,
            season=season,
            source=source,
            unverified=unverified,
        )

        scene_number_response.additional_properties = d
        return scene_number_response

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
