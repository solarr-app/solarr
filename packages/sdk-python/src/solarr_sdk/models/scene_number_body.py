from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.scene_number_body_source_type_0 import (
    SceneNumberBodySourceType0,
    check_scene_number_body_source_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="SceneNumberBody")


@_attrs_define
class SceneNumberBody:
    """How release names number one episode: a season with a number, an
    absolute number, or both.

        Attributes:
            episode (str):
            absolute (int | None | Unset):
            number (int | None | Unset):
            season (int | None | Unset):
            source (None | SceneNumberBodySourceType0 | Unset):
    """

    episode: str
    absolute: int | None | Unset = UNSET
    number: int | None | Unset = UNSET
    season: int | None | Unset = UNSET
    source: None | SceneNumberBodySourceType0 | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        episode = self.episode

        absolute: int | None | Unset
        if isinstance(self.absolute, Unset):
            absolute = UNSET
        else:
            absolute = self.absolute

        number: int | None | Unset
        if isinstance(self.number, Unset):
            number = UNSET
        else:
            number = self.number

        season: int | None | Unset
        if isinstance(self.season, Unset):
            season = UNSET
        else:
            season = self.season

        source: None | str | Unset
        if isinstance(self.source, Unset):
            source = UNSET
        elif isinstance(self.source, str):
            source = self.source
        else:
            source = self.source

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "episode": episode,
            }
        )
        if absolute is not UNSET:
            field_dict["absolute"] = absolute
        if number is not UNSET:
            field_dict["number"] = number
        if season is not UNSET:
            field_dict["season"] = season
        if source is not UNSET:
            field_dict["source"] = source

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        episode = d.pop("episode")

        def _parse_absolute(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        absolute = _parse_absolute(d.pop("absolute", UNSET))

        def _parse_number(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        number = _parse_number(d.pop("number", UNSET))

        def _parse_season(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        season = _parse_season(d.pop("season", UNSET))

        def _parse_source(data: object) -> None | SceneNumberBodySourceType0 | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                source_type_0 = check_scene_number_body_source_type_0(data)

                return source_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | SceneNumberBodySourceType0 | Unset, data)

        source = _parse_source(d.pop("source", UNSET))

        scene_number_body = cls(
            episode=episode,
            absolute=absolute,
            number=number,
            season=season,
            source=source,
        )

        scene_number_body.additional_properties = d
        return scene_number_body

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
