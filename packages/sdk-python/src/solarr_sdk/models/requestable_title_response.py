from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.requestable_title_response_cover_aspect import (
    RequestableTitleResponseCoverAspect,
    check_requestable_title_response_cover_aspect,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.own_request_response import OwnRequestResponse
    from ..models.request_holding_response import RequestHoldingResponse
    from ..models.requestable_part_response import RequestablePartResponse


T = TypeVar("T", bound="RequestableTitleResponse")


@_attrs_define
class RequestableTitleResponse:
    """
    Attributes:
        abridged (bool | None):
        authors (list[str]):
        certification (None | str):
        collection_position (None | str):
        collection_title (None | str):
        digital_release (datetime.date | None):
        genres (list[str]):
        has_backdrop (bool):
        has_poster (bool):
        holding (None | RequestHoldingResponse):
        kind (str):
        namespace (str):
        narrators (list[str]):
        network (None | str):
        overview (str):
        parts (list[RequestablePartResponse] | None):
        physical_release (datetime.date | None):
        publisher (None | str):
        rating (float | None):
        rating_votes (int | None):
        requestable (bool):
        requests (list[OwnRequestResponse]):
        runtime_minutes (int | None):
        status (None | str):
        studio (None | str):
        theatrical_release (datetime.date | None):
        title (str):
        trailer_id (None | str):
        value (str):
        year (int | None):
        cover_aspect (RequestableTitleResponseCoverAspect | Unset):  Default: 'poster'.
    """

    abridged: bool | None
    authors: list[str]
    certification: None | str
    collection_position: None | str
    collection_title: None | str
    digital_release: datetime.date | None
    genres: list[str]
    has_backdrop: bool
    has_poster: bool
    holding: None | RequestHoldingResponse
    kind: str
    namespace: str
    narrators: list[str]
    network: None | str
    overview: str
    parts: list[RequestablePartResponse] | None
    physical_release: datetime.date | None
    publisher: None | str
    rating: float | None
    rating_votes: int | None
    requestable: bool
    requests: list[OwnRequestResponse]
    runtime_minutes: int | None
    status: None | str
    studio: None | str
    theatrical_release: datetime.date | None
    title: str
    trailer_id: None | str
    value: str
    year: int | None
    cover_aspect: RequestableTitleResponseCoverAspect | Unset = "poster"
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.own_request_response import OwnRequestResponse  # noqa: PLC0415
        from ..models.request_holding_response import RequestHoldingResponse  # noqa: PLC0415
        from ..models.requestable_part_response import RequestablePartResponse  # noqa: PLC0415

        abridged: bool | None
        abridged = self.abridged

        authors = self.authors

        certification: None | str
        certification = self.certification

        collection_position: None | str
        collection_position = self.collection_position

        collection_title: None | str
        collection_title = self.collection_title

        digital_release: None | str
        if isinstance(self.digital_release, datetime.date):
            digital_release = self.digital_release.isoformat()
        else:
            digital_release = self.digital_release

        genres = self.genres

        has_backdrop = self.has_backdrop

        has_poster = self.has_poster

        holding: dict[str, Any] | None
        if isinstance(self.holding, RequestHoldingResponse):
            holding = self.holding.to_dict()
        else:
            holding = self.holding

        kind = self.kind

        namespace = self.namespace

        narrators = self.narrators

        network: None | str
        network = self.network

        overview = self.overview

        parts: list[dict[str, Any]] | None
        if isinstance(self.parts, list):
            parts = []
            for parts_type_0_item_data in self.parts:
                parts_type_0_item = parts_type_0_item_data.to_dict()
                parts.append(parts_type_0_item)

        else:
            parts = self.parts

        physical_release: None | str
        if isinstance(self.physical_release, datetime.date):
            physical_release = self.physical_release.isoformat()
        else:
            physical_release = self.physical_release

        publisher: None | str
        publisher = self.publisher

        rating: float | None
        rating = self.rating

        rating_votes: int | None
        rating_votes = self.rating_votes

        requestable = self.requestable

        requests = []
        for requests_item_data in self.requests:
            requests_item = requests_item_data.to_dict()
            requests.append(requests_item)

        runtime_minutes: int | None
        runtime_minutes = self.runtime_minutes

        status: None | str
        status = self.status

        studio: None | str
        studio = self.studio

        theatrical_release: None | str
        if isinstance(self.theatrical_release, datetime.date):
            theatrical_release = self.theatrical_release.isoformat()
        else:
            theatrical_release = self.theatrical_release

        title = self.title

        trailer_id: None | str
        trailer_id = self.trailer_id

        value = self.value

        year: int | None
        year = self.year

        cover_aspect: str | Unset = UNSET
        if not isinstance(self.cover_aspect, Unset):
            cover_aspect = self.cover_aspect

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "abridged": abridged,
                "authors": authors,
                "certification": certification,
                "collection_position": collection_position,
                "collection_title": collection_title,
                "digital_release": digital_release,
                "genres": genres,
                "has_backdrop": has_backdrop,
                "has_poster": has_poster,
                "holding": holding,
                "kind": kind,
                "namespace": namespace,
                "narrators": narrators,
                "network": network,
                "overview": overview,
                "parts": parts,
                "physical_release": physical_release,
                "publisher": publisher,
                "rating": rating,
                "rating_votes": rating_votes,
                "requestable": requestable,
                "requests": requests,
                "runtime_minutes": runtime_minutes,
                "status": status,
                "studio": studio,
                "theatrical_release": theatrical_release,
                "title": title,
                "trailer_id": trailer_id,
                "value": value,
                "year": year,
            }
        )
        if cover_aspect is not UNSET:
            field_dict["cover_aspect"] = cover_aspect

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.own_request_response import OwnRequestResponse  # noqa: PLC0415
        from ..models.request_holding_response import RequestHoldingResponse  # noqa: PLC0415
        from ..models.requestable_part_response import RequestablePartResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_abridged(data: object) -> bool | None:
            if data is None:
                return data
            return cast(bool | None, data)

        abridged = _parse_abridged(d.pop("abridged"))

        authors = cast(list[str], d.pop("authors"))

        def _parse_certification(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        certification = _parse_certification(d.pop("certification"))

        def _parse_collection_position(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        collection_position = _parse_collection_position(d.pop("collection_position"))

        def _parse_collection_title(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        collection_title = _parse_collection_title(d.pop("collection_title"))

        def _parse_digital_release(data: object) -> datetime.date | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                digital_release_type_0 = datetime.date.fromisoformat(data)

                return digital_release_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.date | None, data)

        digital_release = _parse_digital_release(d.pop("digital_release"))

        genres = cast(list[str], d.pop("genres"))

        has_backdrop = d.pop("has_backdrop")

        has_poster = d.pop("has_poster")

        def _parse_holding(data: object) -> None | RequestHoldingResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                holding_type_0 = RequestHoldingResponse.from_dict(data)

                return holding_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | RequestHoldingResponse, data)

        holding = _parse_holding(d.pop("holding"))

        kind = d.pop("kind")

        namespace = d.pop("namespace")

        narrators = cast(list[str], d.pop("narrators"))

        def _parse_network(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        network = _parse_network(d.pop("network"))

        overview = d.pop("overview")

        def _parse_parts(data: object) -> list[RequestablePartResponse] | None:
            if data is None:
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                parts_type_0 = []
                _parts_type_0 = data
                for parts_type_0_item_data in _parts_type_0:
                    parts_type_0_item = RequestablePartResponse.from_dict(
                        parts_type_0_item_data
                    )

                    parts_type_0.append(parts_type_0_item)

                return parts_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(list[RequestablePartResponse] | None, data)

        parts = _parse_parts(d.pop("parts"))

        def _parse_physical_release(data: object) -> datetime.date | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                physical_release_type_0 = datetime.date.fromisoformat(data)

                return physical_release_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.date | None, data)

        physical_release = _parse_physical_release(d.pop("physical_release"))

        def _parse_publisher(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        publisher = _parse_publisher(d.pop("publisher"))

        def _parse_rating(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        rating = _parse_rating(d.pop("rating"))

        def _parse_rating_votes(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        rating_votes = _parse_rating_votes(d.pop("rating_votes"))

        requestable = d.pop("requestable")

        requests = []
        _requests = d.pop("requests")
        for requests_item_data in _requests:
            requests_item = OwnRequestResponse.from_dict(requests_item_data)

            requests.append(requests_item)

        def _parse_runtime_minutes(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        runtime_minutes = _parse_runtime_minutes(d.pop("runtime_minutes"))

        def _parse_status(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        status = _parse_status(d.pop("status"))

        def _parse_studio(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        studio = _parse_studio(d.pop("studio"))

        def _parse_theatrical_release(data: object) -> datetime.date | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                theatrical_release_type_0 = datetime.date.fromisoformat(data)

                return theatrical_release_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.date | None, data)

        theatrical_release = _parse_theatrical_release(d.pop("theatrical_release"))

        title = d.pop("title")

        def _parse_trailer_id(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        trailer_id = _parse_trailer_id(d.pop("trailer_id"))

        value = d.pop("value")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        _cover_aspect = d.pop("cover_aspect", UNSET)
        cover_aspect: RequestableTitleResponseCoverAspect | Unset
        if isinstance(_cover_aspect, Unset):
            cover_aspect = UNSET
        else:
            cover_aspect = check_requestable_title_response_cover_aspect(_cover_aspect)

        requestable_title_response = cls(
            abridged=abridged,
            authors=authors,
            certification=certification,
            collection_position=collection_position,
            collection_title=collection_title,
            digital_release=digital_release,
            genres=genres,
            has_backdrop=has_backdrop,
            has_poster=has_poster,
            holding=holding,
            kind=kind,
            namespace=namespace,
            narrators=narrators,
            network=network,
            overview=overview,
            parts=parts,
            physical_release=physical_release,
            publisher=publisher,
            rating=rating,
            rating_votes=rating_votes,
            requestable=requestable,
            requests=requests,
            runtime_minutes=runtime_minutes,
            status=status,
            studio=studio,
            theatrical_release=theatrical_release,
            title=title,
            trailer_id=trailer_id,
            value=value,
            year=year,
            cover_aspect=cover_aspect,
        )

        requestable_title_response.additional_properties = d
        return requestable_title_response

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
