from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.request_candidate_response_cover_aspect import (
    RequestCandidateResponseCoverAspect,
    check_request_candidate_response_cover_aspect,
)
from ..models.request_candidate_response_request_status_type_0 import (
    RequestCandidateResponseRequestStatusType0,
    check_request_candidate_response_request_status_type_0,
)
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.request_holding_response import RequestHoldingResponse


T = TypeVar("T", bound="RequestCandidateResponse")


@_attrs_define
class RequestCandidateResponse:
    """
    Attributes:
        abridged (bool | None):
        authors (list[str]):
        has_backdrop (bool):
        has_poster (bool):
        holding (None | RequestHoldingResponse):
        kind (str):
        namespace (str):
        narrators (list[str]):
        original_title (str):
        overview (str):
        rating (float | None):
        request_status (None | RequestCandidateResponseRequestStatusType0):
        title (str):
        value (str):
        year (int | None):
        cover_aspect (RequestCandidateResponseCoverAspect | Unset):  Default: 'poster'.
    """

    abridged: bool | None
    authors: list[str]
    has_backdrop: bool
    has_poster: bool
    holding: None | RequestHoldingResponse
    kind: str
    namespace: str
    narrators: list[str]
    original_title: str
    overview: str
    rating: float | None
    request_status: None | RequestCandidateResponseRequestStatusType0
    title: str
    value: str
    year: int | None
    cover_aspect: RequestCandidateResponseCoverAspect | Unset = "poster"
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.request_holding_response import RequestHoldingResponse  # noqa: PLC0415

        abridged: bool | None
        abridged = self.abridged

        authors = self.authors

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

        original_title = self.original_title

        overview = self.overview

        rating: float | None
        rating = self.rating

        request_status: None | str
        if isinstance(self.request_status, str):
            request_status = self.request_status
        else:
            request_status = self.request_status

        title = self.title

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
                "has_backdrop": has_backdrop,
                "has_poster": has_poster,
                "holding": holding,
                "kind": kind,
                "namespace": namespace,
                "narrators": narrators,
                "original_title": original_title,
                "overview": overview,
                "rating": rating,
                "request_status": request_status,
                "title": title,
                "value": value,
                "year": year,
            }
        )
        if cover_aspect is not UNSET:
            field_dict["cover_aspect"] = cover_aspect

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.request_holding_response import RequestHoldingResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_abridged(data: object) -> bool | None:
            if data is None:
                return data
            return cast(bool | None, data)

        abridged = _parse_abridged(d.pop("abridged"))

        authors = cast(list[str], d.pop("authors"))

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

        original_title = d.pop("original_title")

        overview = d.pop("overview")

        def _parse_rating(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        rating = _parse_rating(d.pop("rating"))

        def _parse_request_status(
            data: object,
        ) -> None | RequestCandidateResponseRequestStatusType0:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                request_status_type_0 = (
                    check_request_candidate_response_request_status_type_0(data)
                )

                return request_status_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | RequestCandidateResponseRequestStatusType0, data)

        request_status = _parse_request_status(d.pop("request_status"))

        title = d.pop("title")

        value = d.pop("value")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        _cover_aspect = d.pop("cover_aspect", UNSET)
        cover_aspect: RequestCandidateResponseCoverAspect | Unset
        if isinstance(_cover_aspect, Unset):
            cover_aspect = UNSET
        else:
            cover_aspect = check_request_candidate_response_cover_aspect(_cover_aspect)

        request_candidate_response = cls(
            abridged=abridged,
            authors=authors,
            has_backdrop=has_backdrop,
            has_poster=has_poster,
            holding=holding,
            kind=kind,
            namespace=namespace,
            narrators=narrators,
            original_title=original_title,
            overview=overview,
            rating=rating,
            request_status=request_status,
            title=title,
            value=value,
            year=year,
            cover_aspect=cover_aspect,
        )

        request_candidate_response.additional_properties = d
        return request_candidate_response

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
