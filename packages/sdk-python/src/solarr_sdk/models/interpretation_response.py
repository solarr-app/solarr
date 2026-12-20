from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.parsed_episodes_response import ParsedEpisodesResponse
    from ..models.parsed_quality_response import ParsedQualityResponse


T = TypeVar("T", bound="InterpretationResponse")


@_attrs_define
class InterpretationResponse:
    """One way of reading a release name, stated in full.

    A name can be read more than one way — ``One Piece - 1174`` is an absolute
    number and also an S11E74 — so the host answers with readings rather than
    with a reading. Every field here is what this particular reading claims,
    not a merged best guess across all of them.

        Attributes:
            all_titles (list[str]):
            edition (None | str):
            episodes (None | ParsedEpisodesResponse):
            hardcoded_subs (None | str):
            imdb_id (None | str):
            languages (list[str]):
            normalized_title (str):
            quality (ParsedQualityResponse): One release's quality as the parser read it, with how it read it.

                ``source_detection`` and ``resolution_detection`` say where each half came
                from — the name itself, or a fallback the parser applied. A person asking
                why a release was graded the way it was is asking that question, and a
                document that carried only the verdict could not answer it.
            release_group (None | str):
            release_hash (None | str):
            release_title (str):
            subtitle_languages (list[str]):
            title (str):
            title_without_year (str):
            tmdb_id (int | None):
            year (int | None):
    """

    all_titles: list[str]
    edition: None | str
    episodes: None | ParsedEpisodesResponse
    hardcoded_subs: None | str
    imdb_id: None | str
    languages: list[str]
    normalized_title: str
    quality: ParsedQualityResponse
    release_group: None | str
    release_hash: None | str
    release_title: str
    subtitle_languages: list[str]
    title: str
    title_without_year: str
    tmdb_id: int | None
    year: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.parsed_episodes_response import ParsedEpisodesResponse  # noqa: PLC0415
        from ..models.parsed_quality_response import ParsedQualityResponse  # noqa: PLC0415

        all_titles = self.all_titles

        edition: None | str
        edition = self.edition

        episodes: dict[str, Any] | None
        if isinstance(self.episodes, ParsedEpisodesResponse):
            episodes = self.episodes.to_dict()
        else:
            episodes = self.episodes

        hardcoded_subs: None | str
        hardcoded_subs = self.hardcoded_subs

        imdb_id: None | str
        imdb_id = self.imdb_id

        languages = self.languages

        normalized_title = self.normalized_title

        quality = self.quality.to_dict()

        release_group: None | str
        release_group = self.release_group

        release_hash: None | str
        release_hash = self.release_hash

        release_title = self.release_title

        subtitle_languages = self.subtitle_languages

        title = self.title

        title_without_year = self.title_without_year

        tmdb_id: int | None
        tmdb_id = self.tmdb_id

        year: int | None
        year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "all_titles": all_titles,
                "edition": edition,
                "episodes": episodes,
                "hardcoded_subs": hardcoded_subs,
                "imdb_id": imdb_id,
                "languages": languages,
                "normalized_title": normalized_title,
                "quality": quality,
                "release_group": release_group,
                "release_hash": release_hash,
                "release_title": release_title,
                "subtitle_languages": subtitle_languages,
                "title": title,
                "title_without_year": title_without_year,
                "tmdb_id": tmdb_id,
                "year": year,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.parsed_episodes_response import ParsedEpisodesResponse  # noqa: PLC0415
        from ..models.parsed_quality_response import ParsedQualityResponse  # noqa: PLC0415

        d = dict(src_dict)
        all_titles = cast(list[str], d.pop("all_titles"))

        def _parse_edition(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        edition = _parse_edition(d.pop("edition"))

        def _parse_episodes(data: object) -> None | ParsedEpisodesResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                episodes_type_0 = ParsedEpisodesResponse.from_dict(data)

                return episodes_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | ParsedEpisodesResponse, data)

        episodes = _parse_episodes(d.pop("episodes"))

        def _parse_hardcoded_subs(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        hardcoded_subs = _parse_hardcoded_subs(d.pop("hardcoded_subs"))

        def _parse_imdb_id(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        imdb_id = _parse_imdb_id(d.pop("imdb_id"))

        languages = cast(list[str], d.pop("languages"))

        normalized_title = d.pop("normalized_title")

        quality = ParsedQualityResponse.from_dict(d.pop("quality"))

        def _parse_release_group(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        release_group = _parse_release_group(d.pop("release_group"))

        def _parse_release_hash(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        release_hash = _parse_release_hash(d.pop("release_hash"))

        release_title = d.pop("release_title")

        subtitle_languages = cast(list[str], d.pop("subtitle_languages"))

        title = d.pop("title")

        title_without_year = d.pop("title_without_year")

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

        interpretation_response = cls(
            all_titles=all_titles,
            edition=edition,
            episodes=episodes,
            hardcoded_subs=hardcoded_subs,
            imdb_id=imdb_id,
            languages=languages,
            normalized_title=normalized_title,
            quality=quality,
            release_group=release_group,
            release_hash=release_hash,
            release_title=release_title,
            subtitle_languages=subtitle_languages,
            title=title,
            title_without_year=title_without_year,
            tmdb_id=tmdb_id,
            year=year,
        )

        interpretation_response.additional_properties = d
        return interpretation_response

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
