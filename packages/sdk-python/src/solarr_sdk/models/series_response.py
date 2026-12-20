from __future__ import annotations

from collections.abc import Mapping
from typing import (
    TYPE_CHECKING,
    Any,
    BinaryIO,
    Generator,
    Literal,
    TextIO,
    TypeVar,
    cast,
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.series_episode_response import SeriesEpisodeResponse
    from ..models.series_title_response import SeriesTitleResponse
    from ..models.target_details_response import TargetDetailsResponse


T = TypeVar("T", bound="SeriesResponse")


@_attrs_define
class SeriesResponse:
    """A series record, with where the host keeps it and its episodes.

    Attributes:
        aliases (list[SeriesTitleResponse]):
        details (None | TargetDetailsResponse):
        episodes (list[SeriesEpisodeResponse]):
        imdb_id (None | str):
        key (str):
        kind (Literal['series']):
        preferred_shape (None | str):
        title (str):
        tmdb_id (int | None):
        tvdb_id (int | None):
    """

    aliases: list[SeriesTitleResponse]
    details: None | TargetDetailsResponse
    episodes: list[SeriesEpisodeResponse]
    imdb_id: None | str
    key: str
    kind: Literal["series"]
    preferred_shape: None | str
    title: str
    tmdb_id: int | None
    tvdb_id: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.series_episode_response import SeriesEpisodeResponse  # noqa: PLC0415
        from ..models.series_title_response import SeriesTitleResponse  # noqa: PLC0415
        from ..models.target_details_response import TargetDetailsResponse  # noqa: PLC0415

        aliases = []
        for aliases_item_data in self.aliases:
            aliases_item = aliases_item_data.to_dict()
            aliases.append(aliases_item)

        details: dict[str, Any] | None
        if isinstance(self.details, TargetDetailsResponse):
            details = self.details.to_dict()
        else:
            details = self.details

        episodes = []
        for episodes_item_data in self.episodes:
            episodes_item = episodes_item_data.to_dict()
            episodes.append(episodes_item)

        imdb_id: None | str
        imdb_id = self.imdb_id

        key = self.key

        kind = self.kind

        preferred_shape: None | str
        preferred_shape = self.preferred_shape

        title = self.title

        tmdb_id: int | None
        tmdb_id = self.tmdb_id

        tvdb_id: int | None
        tvdb_id = self.tvdb_id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "aliases": aliases,
                "details": details,
                "episodes": episodes,
                "imdb_id": imdb_id,
                "key": key,
                "kind": kind,
                "preferred_shape": preferred_shape,
                "title": title,
                "tmdb_id": tmdb_id,
                "tvdb_id": tvdb_id,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.series_episode_response import SeriesEpisodeResponse  # noqa: PLC0415
        from ..models.series_title_response import SeriesTitleResponse  # noqa: PLC0415
        from ..models.target_details_response import TargetDetailsResponse  # noqa: PLC0415

        d = dict(src_dict)
        aliases = []
        _aliases = d.pop("aliases")
        for aliases_item_data in _aliases:
            aliases_item = SeriesTitleResponse.from_dict(aliases_item_data)

            aliases.append(aliases_item)

        def _parse_details(data: object) -> None | TargetDetailsResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                details_type_0 = TargetDetailsResponse.from_dict(data)

                return details_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | TargetDetailsResponse, data)

        details = _parse_details(d.pop("details"))

        episodes = []
        _episodes = d.pop("episodes")
        for episodes_item_data in _episodes:
            episodes_item = SeriesEpisodeResponse.from_dict(episodes_item_data)

            episodes.append(episodes_item)

        def _parse_imdb_id(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        imdb_id = _parse_imdb_id(d.pop("imdb_id"))

        key = d.pop("key")

        kind = cast(Literal["series"], d.pop("kind"))
        if kind != "series":
            raise ValueError(f"kind must match const 'series', got '{kind}'")

        def _parse_preferred_shape(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        preferred_shape = _parse_preferred_shape(d.pop("preferred_shape"))

        title = d.pop("title")

        def _parse_tmdb_id(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        tmdb_id = _parse_tmdb_id(d.pop("tmdb_id"))

        def _parse_tvdb_id(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        tvdb_id = _parse_tvdb_id(d.pop("tvdb_id"))

        series_response = cls(
            aliases=aliases,
            details=details,
            episodes=episodes,
            imdb_id=imdb_id,
            key=key,
            kind=kind,
            preferred_shape=preferred_shape,
            title=title,
            tmdb_id=tmdb_id,
            tvdb_id=tvdb_id,
        )

        series_response.additional_properties = d
        return series_response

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
