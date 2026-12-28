from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.held_target_response import HeldTargetResponse


T = TypeVar("T", bound="MetadataCandidateResponse")


@_attrs_define
class MetadataCandidateResponse:
    """One discovery hit as a client chooses from it.

    ``held`` is null for a title to add; only an add turns a candidate into a
    library fact. ``namespace`` and ``id`` are repeated back to the
    host verbatim, which is what makes the add idempotent.

        Attributes:
            abridged (bool | None):
            authors (list[str]):
            held (HeldTargetResponse | None):
            id (str):
            kind (str):
            namespace (str):
            narrators (list[str]):
            original_title (str):
            overview (str):
            poster (bool):
            title (str):
            year (int | None):
    """

    abridged: bool | None
    authors: list[str]
    held: HeldTargetResponse | None
    id: str
    kind: str
    namespace: str
    narrators: list[str]
    original_title: str
    overview: str
    poster: bool
    title: str
    year: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.held_target_response import HeldTargetResponse  # noqa: PLC0415

        abridged: bool | None
        abridged = self.abridged

        authors = self.authors

        held: dict[str, Any] | None
        if isinstance(self.held, HeldTargetResponse):
            held = self.held.to_dict()
        else:
            held = self.held

        id = self.id

        kind = self.kind

        namespace = self.namespace

        narrators = self.narrators

        original_title = self.original_title

        overview = self.overview

        poster = self.poster

        title = self.title

        year: int | None
        year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "abridged": abridged,
                "authors": authors,
                "held": held,
                "id": id,
                "kind": kind,
                "namespace": namespace,
                "narrators": narrators,
                "original_title": original_title,
                "overview": overview,
                "poster": poster,
                "title": title,
                "year": year,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.held_target_response import HeldTargetResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_abridged(data: object) -> bool | None:
            if data is None:
                return data
            return cast(bool | None, data)

        abridged = _parse_abridged(d.pop("abridged"))

        authors = cast(list[str], d.pop("authors"))

        def _parse_held(data: object) -> HeldTargetResponse | None:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                held_type_0 = HeldTargetResponse.from_dict(data)

                return held_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(HeldTargetResponse | None, data)

        held = _parse_held(d.pop("held"))

        id = d.pop("id")

        kind = d.pop("kind")

        namespace = d.pop("namespace")

        narrators = cast(list[str], d.pop("narrators"))

        original_title = d.pop("original_title")

        overview = d.pop("overview")

        poster = d.pop("poster")

        title = d.pop("title")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        metadata_candidate_response = cls(
            abridged=abridged,
            authors=authors,
            held=held,
            id=id,
            kind=kind,
            namespace=namespace,
            narrators=narrators,
            original_title=original_title,
            overview=overview,
            poster=poster,
            title=title,
            year=year,
        )

        metadata_candidate_response.additional_properties = d
        return metadata_candidate_response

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
