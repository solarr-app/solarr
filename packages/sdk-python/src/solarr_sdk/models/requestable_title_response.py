from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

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
        authors (list[str]):
        genres (list[str]):
        has_poster (bool):
        holding (None | RequestHoldingResponse):
        kind (str):
        namespace (str):
        narrators (list[str]):
        overview (str):
        parts (list[RequestablePartResponse] | None):
        rating (float | None):
        requests (list[OwnRequestResponse]):
        runtime_minutes (int | None):
        title (str):
        value (str):
        year (int | None):
    """

    authors: list[str]
    genres: list[str]
    has_poster: bool
    holding: None | RequestHoldingResponse
    kind: str
    namespace: str
    narrators: list[str]
    overview: str
    parts: list[RequestablePartResponse] | None
    rating: float | None
    requests: list[OwnRequestResponse]
    runtime_minutes: int | None
    title: str
    value: str
    year: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.own_request_response import OwnRequestResponse  # noqa: PLC0415
        from ..models.request_holding_response import RequestHoldingResponse  # noqa: PLC0415
        from ..models.requestable_part_response import RequestablePartResponse  # noqa: PLC0415

        authors = self.authors

        genres = self.genres

        has_poster = self.has_poster

        holding: dict[str, Any] | None
        if isinstance(self.holding, RequestHoldingResponse):
            holding = self.holding.to_dict()
        else:
            holding = self.holding

        kind = self.kind

        namespace = self.namespace

        narrators = self.narrators

        overview = self.overview

        parts: list[dict[str, Any]] | None
        if isinstance(self.parts, list):
            parts = []
            for parts_type_0_item_data in self.parts:
                parts_type_0_item = parts_type_0_item_data.to_dict()
                parts.append(parts_type_0_item)

        else:
            parts = self.parts

        rating: float | None
        rating = self.rating

        requests = []
        for requests_item_data in self.requests:
            requests_item = requests_item_data.to_dict()
            requests.append(requests_item)

        runtime_minutes: int | None
        runtime_minutes = self.runtime_minutes

        title = self.title

        value = self.value

        year: int | None
        year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "authors": authors,
                "genres": genres,
                "has_poster": has_poster,
                "holding": holding,
                "kind": kind,
                "namespace": namespace,
                "narrators": narrators,
                "overview": overview,
                "parts": parts,
                "rating": rating,
                "requests": requests,
                "runtime_minutes": runtime_minutes,
                "title": title,
                "value": value,
                "year": year,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.own_request_response import OwnRequestResponse  # noqa: PLC0415
        from ..models.request_holding_response import RequestHoldingResponse  # noqa: PLC0415
        from ..models.requestable_part_response import RequestablePartResponse  # noqa: PLC0415

        d = dict(src_dict)
        authors = cast(list[str], d.pop("authors"))

        genres = cast(list[str], d.pop("genres"))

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

        def _parse_rating(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        rating = _parse_rating(d.pop("rating"))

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

        title = d.pop("title")

        value = d.pop("value")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        requestable_title_response = cls(
            authors=authors,
            genres=genres,
            has_poster=has_poster,
            holding=holding,
            kind=kind,
            namespace=namespace,
            narrators=narrators,
            overview=overview,
            parts=parts,
            rating=rating,
            requests=requests,
            runtime_minutes=runtime_minutes,
            title=title,
            value=value,
            year=year,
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
