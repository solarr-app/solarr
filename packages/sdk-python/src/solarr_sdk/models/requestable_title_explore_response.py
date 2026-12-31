from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.external_link_response import ExternalLinkResponse
    from ..models.request_candidate_response import RequestCandidateResponse
    from ..models.requestable_cast_member_response import RequestableCastMemberResponse
    from ..models.requestable_collection_response import RequestableCollectionResponse
    from ..models.requestable_crew_member_response import RequestableCrewMemberResponse


T = TypeVar("T", bound="RequestableTitleExploreResponse")


@_attrs_define
class RequestableTitleExploreResponse:
    """
    Attributes:
        budget (int | None):
        cast (list[RequestableCastMemberResponse]):
        collection (None | RequestableCollectionResponse):
        crew (list[RequestableCrewMemberResponse]):
        external_links (list[ExternalLinkResponse]):
        original_country (str):
        original_language (str):
        original_title (str):
        recommendations (list[RequestCandidateResponse]):
        revenue (int | None):
        similar (list[RequestCandidateResponse]):
        tagline (str):
    """

    budget: int | None
    cast: list[RequestableCastMemberResponse]
    collection: None | RequestableCollectionResponse
    crew: list[RequestableCrewMemberResponse]
    external_links: list[ExternalLinkResponse]
    original_country: str
    original_language: str
    original_title: str
    recommendations: list[RequestCandidateResponse]
    revenue: int | None
    similar: list[RequestCandidateResponse]
    tagline: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.external_link_response import ExternalLinkResponse  # noqa: PLC0415
        from ..models.request_candidate_response import RequestCandidateResponse  # noqa: PLC0415
        from ..models.requestable_cast_member_response import (
            RequestableCastMemberResponse,  # noqa: PLC0415
        )
        from ..models.requestable_collection_response import (
            RequestableCollectionResponse,  # noqa: PLC0415
        )
        from ..models.requestable_crew_member_response import (
            RequestableCrewMemberResponse,  # noqa: PLC0415
        )

        budget: int | None
        budget = self.budget

        cast = []
        for cast_item_data in self.cast:
            cast_item = cast_item_data.to_dict()
            cast.append(cast_item)

        collection: dict[str, Any] | None
        if isinstance(self.collection, RequestableCollectionResponse):
            collection = self.collection.to_dict()
        else:
            collection = self.collection

        crew = []
        for crew_item_data in self.crew:
            crew_item = crew_item_data.to_dict()
            crew.append(crew_item)

        external_links = []
        for external_links_item_data in self.external_links:
            external_links_item = external_links_item_data.to_dict()
            external_links.append(external_links_item)

        original_country = self.original_country

        original_language = self.original_language

        original_title = self.original_title

        recommendations = []
        for recommendations_item_data in self.recommendations:
            recommendations_item = recommendations_item_data.to_dict()
            recommendations.append(recommendations_item)

        revenue: int | None
        revenue = self.revenue

        similar = []
        for similar_item_data in self.similar:
            similar_item = similar_item_data.to_dict()
            similar.append(similar_item)

        tagline = self.tagline

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "budget": budget,
                "cast": cast,
                "collection": collection,
                "crew": crew,
                "external_links": external_links,
                "original_country": original_country,
                "original_language": original_language,
                "original_title": original_title,
                "recommendations": recommendations,
                "revenue": revenue,
                "similar": similar,
                "tagline": tagline,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.external_link_response import ExternalLinkResponse  # noqa: PLC0415
        from ..models.request_candidate_response import RequestCandidateResponse  # noqa: PLC0415
        from ..models.requestable_cast_member_response import (
            RequestableCastMemberResponse,  # noqa: PLC0415
        )
        from ..models.requestable_collection_response import (
            RequestableCollectionResponse,  # noqa: PLC0415
        )
        from ..models.requestable_crew_member_response import (
            RequestableCrewMemberResponse,  # noqa: PLC0415
        )

        d = dict(src_dict)

        def _parse_budget(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        budget = _parse_budget(d.pop("budget"))

        cast = []
        _cast = d.pop("cast")
        for cast_item_data in _cast:
            cast_item = RequestableCastMemberResponse.from_dict(cast_item_data)

            cast.append(cast_item)

        def _parse_collection(data: object) -> None | RequestableCollectionResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                collection_type_0 = RequestableCollectionResponse.from_dict(data)

                return collection_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | RequestableCollectionResponse, data)

        collection = _parse_collection(d.pop("collection"))

        crew = []
        _crew = d.pop("crew")
        for crew_item_data in _crew:
            crew_item = RequestableCrewMemberResponse.from_dict(crew_item_data)

            crew.append(crew_item)

        external_links = []
        _external_links = d.pop("external_links")
        for external_links_item_data in _external_links:
            external_links_item = ExternalLinkResponse.from_dict(
                external_links_item_data
            )

            external_links.append(external_links_item)

        original_country = d.pop("original_country")

        original_language = d.pop("original_language")

        original_title = d.pop("original_title")

        recommendations = []
        _recommendations = d.pop("recommendations")
        for recommendations_item_data in _recommendations:
            recommendations_item = RequestCandidateResponse.from_dict(
                recommendations_item_data
            )

            recommendations.append(recommendations_item)

        def _parse_revenue(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        revenue = _parse_revenue(d.pop("revenue"))

        similar = []
        _similar = d.pop("similar")
        for similar_item_data in _similar:
            similar_item = RequestCandidateResponse.from_dict(similar_item_data)

            similar.append(similar_item)

        tagline = d.pop("tagline")

        requestable_title_explore_response = cls(
            budget=budget,
            cast=cast,
            collection=collection,
            crew=crew,
            external_links=external_links,
            original_country=original_country,
            original_language=original_language,
            original_title=original_title,
            recommendations=recommendations,
            revenue=revenue,
            similar=similar,
            tagline=tagline,
        )

        requestable_title_explore_response.additional_properties = d
        return requestable_title_explore_response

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
