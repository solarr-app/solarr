from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="TestedReleaseResponse")


@_attrs_define
class TestedReleaseResponse:
    """The tested title as the parser read it.

    Exactly the attributes a specification is allowed to test, so a reader can
    tell a format that disagrees from a title that parsed unexpectedly.

        Attributes:
            edition (None | str):
            languages (list[str]):
            modifier (str):
            release_group (None | str):
            resolution (int):
            source (str):
            subtitle_languages (list[str]):
            title (str):
            year (int | None):
    """

    edition: None | str
    languages: list[str]
    modifier: str
    release_group: None | str
    resolution: int
    source: str
    subtitle_languages: list[str]
    title: str
    year: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        edition: None | str
        edition = self.edition

        languages = self.languages

        modifier = self.modifier

        release_group: None | str
        release_group = self.release_group

        resolution = self.resolution

        source = self.source

        subtitle_languages = self.subtitle_languages

        title = self.title

        year: int | None
        year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "edition": edition,
                "languages": languages,
                "modifier": modifier,
                "release_group": release_group,
                "resolution": resolution,
                "source": source,
                "subtitle_languages": subtitle_languages,
                "title": title,
                "year": year,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_edition(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        edition = _parse_edition(d.pop("edition"))

        languages = cast(list[str], d.pop("languages"))

        modifier = d.pop("modifier")

        def _parse_release_group(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        release_group = _parse_release_group(d.pop("release_group"))

        resolution = d.pop("resolution")

        source = d.pop("source")

        subtitle_languages = cast(list[str], d.pop("subtitle_languages"))

        title = d.pop("title")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        tested_release_response = cls(
            edition=edition,
            languages=languages,
            modifier=modifier,
            release_group=release_group,
            resolution=resolution,
            source=source,
            subtitle_languages=subtitle_languages,
            title=title,
            year=year,
        )

        tested_release_response.additional_properties = d
        return tested_release_response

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
