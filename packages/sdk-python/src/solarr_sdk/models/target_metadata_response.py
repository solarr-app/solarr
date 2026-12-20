from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.metadata_alternate_title_response import (
        MetadataAlternateTitleResponse,
    )
    from ..models.metadata_identifier_response import MetadataIdentifierResponse
    from ..models.metadata_rating_response import MetadataRatingResponse


T = TypeVar("T", bound="TargetMetadataResponse")


@_attrs_define
class TargetMetadataResponse:
    """What a metadata provider said about a target, as the host stored it.

    The whole document is nullable on its parent, and for the same reason
    :class:`TargetDetailsResponse` is: "the host was never told" and "the host
    was told nothing" are different facts (ADR-0026). A target nothing has
    fetched metadata for answers null here, not a document of empty strings and
    empty lists — that would be a provider's answer that this work has no
    overview and no genres, which is a claim nobody made.

    Inside the document the opposite rule holds. A provider that answered is
    answering for every field, so a blank overview here is the provider's own
    blank, kept as it came rather than turned back into an absence.

    ``provider`` and ``refreshed`` say whose answer this is and how old it is.
    Stored metadata is a snapshot, not a live read: a page that shows a rating
    without saying when it was fetched is showing a number whose age only the
    host knows.

        Attributes:
            alternate_titles (list[MetadataAlternateTitleResponse]):
            certification (str):
            genres (list[str]):
            identifiers (list[MetadataIdentifierResponse]):
            network (str):
            original_language (str):
            original_title (str):
            overview (str):
            provider (str):
            ratings (list[MetadataRatingResponse]):
            refreshed (str):
            runtime_minutes (int | None):
            status (str):
            studio (str):
    """

    alternate_titles: list[MetadataAlternateTitleResponse]
    certification: str
    genres: list[str]
    identifiers: list[MetadataIdentifierResponse]
    network: str
    original_language: str
    original_title: str
    overview: str
    provider: str
    ratings: list[MetadataRatingResponse]
    refreshed: str
    runtime_minutes: int | None
    status: str
    studio: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.metadata_alternate_title_response import (
            MetadataAlternateTitleResponse,  # noqa: PLC0415
        )
        from ..models.metadata_identifier_response import MetadataIdentifierResponse  # noqa: PLC0415
        from ..models.metadata_rating_response import MetadataRatingResponse  # noqa: PLC0415

        alternate_titles = []
        for alternate_titles_item_data in self.alternate_titles:
            alternate_titles_item = alternate_titles_item_data.to_dict()
            alternate_titles.append(alternate_titles_item)

        certification = self.certification

        genres = self.genres

        identifiers = []
        for identifiers_item_data in self.identifiers:
            identifiers_item = identifiers_item_data.to_dict()
            identifiers.append(identifiers_item)

        network = self.network

        original_language = self.original_language

        original_title = self.original_title

        overview = self.overview

        provider = self.provider

        ratings = []
        for ratings_item_data in self.ratings:
            ratings_item = ratings_item_data.to_dict()
            ratings.append(ratings_item)

        refreshed = self.refreshed

        runtime_minutes: int | None
        runtime_minutes = self.runtime_minutes

        status = self.status

        studio = self.studio

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "alternate_titles": alternate_titles,
                "certification": certification,
                "genres": genres,
                "identifiers": identifiers,
                "network": network,
                "original_language": original_language,
                "original_title": original_title,
                "overview": overview,
                "provider": provider,
                "ratings": ratings,
                "refreshed": refreshed,
                "runtime_minutes": runtime_minutes,
                "status": status,
                "studio": studio,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.metadata_alternate_title_response import (
            MetadataAlternateTitleResponse,  # noqa: PLC0415
        )
        from ..models.metadata_identifier_response import MetadataIdentifierResponse  # noqa: PLC0415
        from ..models.metadata_rating_response import MetadataRatingResponse  # noqa: PLC0415

        d = dict(src_dict)
        alternate_titles = []
        _alternate_titles = d.pop("alternate_titles")
        for alternate_titles_item_data in _alternate_titles:
            alternate_titles_item = MetadataAlternateTitleResponse.from_dict(
                alternate_titles_item_data
            )

            alternate_titles.append(alternate_titles_item)

        certification = d.pop("certification")

        genres = cast(list[str], d.pop("genres"))

        identifiers = []
        _identifiers = d.pop("identifiers")
        for identifiers_item_data in _identifiers:
            identifiers_item = MetadataIdentifierResponse.from_dict(
                identifiers_item_data
            )

            identifiers.append(identifiers_item)

        network = d.pop("network")

        original_language = d.pop("original_language")

        original_title = d.pop("original_title")

        overview = d.pop("overview")

        provider = d.pop("provider")

        ratings = []
        _ratings = d.pop("ratings")
        for ratings_item_data in _ratings:
            ratings_item = MetadataRatingResponse.from_dict(ratings_item_data)

            ratings.append(ratings_item)

        refreshed = d.pop("refreshed")

        def _parse_runtime_minutes(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        runtime_minutes = _parse_runtime_minutes(d.pop("runtime_minutes"))

        status = d.pop("status")

        studio = d.pop("studio")

        target_metadata_response = cls(
            alternate_titles=alternate_titles,
            certification=certification,
            genres=genres,
            identifiers=identifiers,
            network=network,
            original_language=original_language,
            original_title=original_title,
            overview=overview,
            provider=provider,
            ratings=ratings,
            refreshed=refreshed,
            runtime_minutes=runtime_minutes,
            status=status,
            studio=studio,
        )

        target_metadata_response.additional_properties = d
        return target_metadata_response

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
