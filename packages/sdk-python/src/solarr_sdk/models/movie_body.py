from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.minimum_availability import (
    MinimumAvailability,
    check_minimum_availability,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.details_body import DetailsBody
    from ..models.edition_body import EditionBody


T = TypeVar("T", bound="MovieBody")


@_attrs_define
class MovieBody:
    """
    Attributes:
        editions (list[EditionBody]):
        key (str):
        title (str):
        aliases (list[str] | Unset):
        details (DetailsBody | None | Unset):
        imdb_id (None | str | Unset):
        minimum_availability (MinimumAvailability | None | Unset):
        tmdb_id (int | None | Unset):
        year (int | None | Unset):
    """

    editions: list[EditionBody]
    key: str
    title: str
    aliases: list[str] | Unset = UNSET
    details: DetailsBody | None | Unset = UNSET
    imdb_id: None | str | Unset = UNSET
    minimum_availability: MinimumAvailability | None | Unset = UNSET
    tmdb_id: int | None | Unset = UNSET
    year: int | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.details_body import DetailsBody  # noqa: PLC0415
        from ..models.edition_body import EditionBody  # noqa: PLC0415

        editions = []
        for editions_item_data in self.editions:
            editions_item = editions_item_data.to_dict()
            editions.append(editions_item)

        key = self.key

        title = self.title

        aliases: list[str] | Unset = UNSET
        if not isinstance(self.aliases, Unset):
            aliases = self.aliases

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

        minimum_availability: None | str | Unset
        if isinstance(self.minimum_availability, Unset):
            minimum_availability = UNSET
        elif isinstance(self.minimum_availability, str):
            minimum_availability = self.minimum_availability
        else:
            minimum_availability = self.minimum_availability

        tmdb_id: int | None | Unset
        if isinstance(self.tmdb_id, Unset):
            tmdb_id = UNSET
        else:
            tmdb_id = self.tmdb_id

        year: int | None | Unset
        if isinstance(self.year, Unset):
            year = UNSET
        else:
            year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "editions": editions,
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
        if minimum_availability is not UNSET:
            field_dict["minimum_availability"] = minimum_availability
        if tmdb_id is not UNSET:
            field_dict["tmdb_id"] = tmdb_id
        if year is not UNSET:
            field_dict["year"] = year

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.details_body import DetailsBody  # noqa: PLC0415
        from ..models.edition_body import EditionBody  # noqa: PLC0415

        d = dict(src_dict)
        editions = []
        _editions = d.pop("editions")
        for editions_item_data in _editions:
            editions_item = EditionBody.from_dict(editions_item_data)

            editions.append(editions_item)

        key = d.pop("key")

        title = d.pop("title")

        aliases = cast(list[str], d.pop("aliases", UNSET))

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

        def _parse_minimum_availability(
            data: object,
        ) -> MinimumAvailability | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                minimum_availability_type_0 = check_minimum_availability(data)

                return minimum_availability_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(MinimumAvailability | None | Unset, data)

        minimum_availability = _parse_minimum_availability(
            d.pop("minimum_availability", UNSET)
        )

        def _parse_tmdb_id(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        tmdb_id = _parse_tmdb_id(d.pop("tmdb_id", UNSET))

        def _parse_year(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        year = _parse_year(d.pop("year", UNSET))

        movie_body = cls(
            editions=editions,
            key=key,
            title=title,
            aliases=aliases,
            details=details,
            imdb_id=imdb_id,
            minimum_availability=minimum_availability,
            tmdb_id=tmdb_id,
            year=year,
        )

        movie_body.additional_properties = d
        return movie_body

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
