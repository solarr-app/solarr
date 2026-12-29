from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestCandidateResponse")


@_attrs_define
class RequestCandidateResponse:
    """
    Attributes:
        abridged (bool | None):
        authors (list[str]):
        has_poster (bool):
        kind (str):
        namespace (str):
        narrators (list[str]):
        original_title (str):
        overview (str):
        title (str):
        value (str):
        year (int | None):
    """

    abridged: bool | None
    authors: list[str]
    has_poster: bool
    kind: str
    namespace: str
    narrators: list[str]
    original_title: str
    overview: str
    title: str
    value: str
    year: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        abridged: bool | None
        abridged = self.abridged

        authors = self.authors

        has_poster = self.has_poster

        kind = self.kind

        namespace = self.namespace

        narrators = self.narrators

        original_title = self.original_title

        overview = self.overview

        title = self.title

        value = self.value

        year: int | None
        year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "abridged": abridged,
                "authors": authors,
                "has_poster": has_poster,
                "kind": kind,
                "namespace": namespace,
                "narrators": narrators,
                "original_title": original_title,
                "overview": overview,
                "title": title,
                "value": value,
                "year": year,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_abridged(data: object) -> bool | None:
            if data is None:
                return data
            return cast(bool | None, data)

        abridged = _parse_abridged(d.pop("abridged"))

        authors = cast(list[str], d.pop("authors"))

        has_poster = d.pop("has_poster")

        kind = d.pop("kind")

        namespace = d.pop("namespace")

        narrators = cast(list[str], d.pop("narrators"))

        original_title = d.pop("original_title")

        overview = d.pop("overview")

        title = d.pop("title")

        value = d.pop("value")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        request_candidate_response = cls(
            abridged=abridged,
            authors=authors,
            has_poster=has_poster,
            kind=kind,
            namespace=namespace,
            narrators=narrators,
            original_title=original_title,
            overview=overview,
            title=title,
            value=value,
            year=year,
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
