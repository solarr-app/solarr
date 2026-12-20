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
    from ..models.movie_edition_response import MovieEditionResponse
    from ..models.target_details_response import TargetDetailsResponse


T = TypeVar("T", bound="MovieResponse")


@_attrs_define
class MovieResponse:
    """A movie record, with where the host keeps it.

    Attributes:
        aliases (list[str]):
        details (None | TargetDetailsResponse):
        editions (list[MovieEditionResponse]):
        imdb_id (None | str):
        key (str):
        kind (Literal['movie']):
        minimum_availability (str):
        title (str):
        tmdb_id (int | None):
        year (int | None):
    """

    aliases: list[str]
    details: None | TargetDetailsResponse
    editions: list[MovieEditionResponse]
    imdb_id: None | str
    key: str
    kind: Literal["movie"]
    minimum_availability: str
    title: str
    tmdb_id: int | None
    year: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.movie_edition_response import MovieEditionResponse  # noqa: PLC0415
        from ..models.target_details_response import TargetDetailsResponse  # noqa: PLC0415

        aliases = self.aliases

        details: dict[str, Any] | None
        if isinstance(self.details, TargetDetailsResponse):
            details = self.details.to_dict()
        else:
            details = self.details

        editions = []
        for editions_item_data in self.editions:
            editions_item = editions_item_data.to_dict()
            editions.append(editions_item)

        imdb_id: None | str
        imdb_id = self.imdb_id

        key = self.key

        kind = self.kind

        minimum_availability = self.minimum_availability

        title = self.title

        tmdb_id: int | None
        tmdb_id = self.tmdb_id

        year: int | None
        year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "aliases": aliases,
                "details": details,
                "editions": editions,
                "imdb_id": imdb_id,
                "key": key,
                "kind": kind,
                "minimum_availability": minimum_availability,
                "title": title,
                "tmdb_id": tmdb_id,
                "year": year,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.movie_edition_response import MovieEditionResponse  # noqa: PLC0415
        from ..models.target_details_response import TargetDetailsResponse  # noqa: PLC0415

        d = dict(src_dict)
        aliases = cast(list[str], d.pop("aliases"))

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

        editions = []
        _editions = d.pop("editions")
        for editions_item_data in _editions:
            editions_item = MovieEditionResponse.from_dict(editions_item_data)

            editions.append(editions_item)

        def _parse_imdb_id(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        imdb_id = _parse_imdb_id(d.pop("imdb_id"))

        key = d.pop("key")

        kind = cast(Literal["movie"], d.pop("kind"))
        if kind != "movie":
            raise ValueError(f"kind must match const 'movie', got '{kind}'")

        minimum_availability = d.pop("minimum_availability")

        title = d.pop("title")

        def _parse_tmdb_id(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        tmdb_id = _parse_tmdb_id(d.pop("tmdb_id"))

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        movie_response = cls(
            aliases=aliases,
            details=details,
            editions=editions,
            imdb_id=imdb_id,
            key=key,
            kind=kind,
            minimum_availability=minimum_availability,
            title=title,
            tmdb_id=tmdb_id,
            year=year,
        )

        movie_response.additional_properties = d
        return movie_response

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
