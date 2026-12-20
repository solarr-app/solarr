from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.alias_body import AliasBody
    from ..models.details_body import DetailsBody
    from ..models.episode_body import EpisodeBody


T = TypeVar("T", bound="SeriesBody")


@_attrs_define
class SeriesBody:
    """
    Attributes:
        episodes (list[EpisodeBody]):
        key (str):
        title (str):
        aliases (list[AliasBody] | Unset):
        details (DetailsBody | None | Unset):
        imdb_id (None | str | Unset):
        preferred_shape (None | str | Unset):
        tmdb_id (int | None | Unset):
        tvdb_id (int | None | Unset):
    """

    episodes: list[EpisodeBody]
    key: str
    title: str
    aliases: list[AliasBody] | Unset = UNSET
    details: DetailsBody | None | Unset = UNSET
    imdb_id: None | str | Unset = UNSET
    preferred_shape: None | str | Unset = UNSET
    tmdb_id: int | None | Unset = UNSET
    tvdb_id: int | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.alias_body import AliasBody  # noqa: PLC0415
        from ..models.details_body import DetailsBody  # noqa: PLC0415
        from ..models.episode_body import EpisodeBody  # noqa: PLC0415

        episodes = []
        for episodes_item_data in self.episodes:
            episodes_item = episodes_item_data.to_dict()
            episodes.append(episodes_item)

        key = self.key

        title = self.title

        aliases: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.aliases, Unset):
            aliases = []
            for aliases_item_data in self.aliases:
                aliases_item = aliases_item_data.to_dict()
                aliases.append(aliases_item)

        details: dict[str, Any] | None | Unset
        if isinstance(self.details, Unset):
            details = UNSET
        elif isinstance(self.details, DetailsBody):
            details = self.details.to_dict()
        else:
            details = self.details

        imdb_id: None | str | Unset
        if isinstance(self.imdb_id, Unset):
            imdb_id = UNSET
        else:
            imdb_id = self.imdb_id

        preferred_shape: None | str | Unset
        if isinstance(self.preferred_shape, Unset):
            preferred_shape = UNSET
        else:
            preferred_shape = self.preferred_shape

        tmdb_id: int | None | Unset
        if isinstance(self.tmdb_id, Unset):
            tmdb_id = UNSET
        else:
            tmdb_id = self.tmdb_id

        tvdb_id: int | None | Unset
        if isinstance(self.tvdb_id, Unset):
            tvdb_id = UNSET
        else:
            tvdb_id = self.tvdb_id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "episodes": episodes,
                "key": key,
                "title": title,
            }
        )
        if aliases is not UNSET:
            field_dict["aliases"] = aliases
        if details is not UNSET:
            field_dict["details"] = details
        if imdb_id is not UNSET:
            field_dict["imdb_id"] = imdb_id
        if preferred_shape is not UNSET:
            field_dict["preferred_shape"] = preferred_shape
        if tmdb_id is not UNSET:
            field_dict["tmdb_id"] = tmdb_id
        if tvdb_id is not UNSET:
            field_dict["tvdb_id"] = tvdb_id

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.alias_body import AliasBody  # noqa: PLC0415
        from ..models.details_body import DetailsBody  # noqa: PLC0415
        from ..models.episode_body import EpisodeBody  # noqa: PLC0415

        d = dict(src_dict)
        episodes = []
        _episodes = d.pop("episodes")
        for episodes_item_data in _episodes:
            episodes_item = EpisodeBody.from_dict(episodes_item_data)

            episodes.append(episodes_item)

        key = d.pop("key")

        title = d.pop("title")

        _aliases = d.pop("aliases", UNSET)
        aliases: list[AliasBody] | Unset = UNSET
        if _aliases is not UNSET:
            aliases = []
            for aliases_item_data in _aliases:
                aliases_item = AliasBody.from_dict(aliases_item_data)

                aliases.append(aliases_item)

        def _parse_details(data: object) -> DetailsBody | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                details_type_0 = DetailsBody.from_dict(data)

                return details_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(DetailsBody | None | Unset, data)

        details = _parse_details(d.pop("details", UNSET))

        def _parse_imdb_id(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        imdb_id = _parse_imdb_id(d.pop("imdb_id", UNSET))

        def _parse_preferred_shape(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        preferred_shape = _parse_preferred_shape(d.pop("preferred_shape", UNSET))

        def _parse_tmdb_id(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        tmdb_id = _parse_tmdb_id(d.pop("tmdb_id", UNSET))

        def _parse_tvdb_id(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        tvdb_id = _parse_tvdb_id(d.pop("tvdb_id", UNSET))

        series_body = cls(
            episodes=episodes,
            key=key,
            title=title,
            aliases=aliases,
            details=details,
            imdb_id=imdb_id,
            preferred_shape=preferred_shape,
            tmdb_id=tmdb_id,
            tvdb_id=tvdb_id,
        )

        series_body.additional_properties = d
        return series_body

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
