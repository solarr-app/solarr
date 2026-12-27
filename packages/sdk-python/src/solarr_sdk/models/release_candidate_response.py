from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.release_candidate_response_category_type_0 import (
    ReleaseCandidateResponseCategoryType0,
    check_release_candidate_response_category_type_0,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ReleaseCandidateResponse")


@_attrs_define
class ReleaseCandidateResponse:
    """One judged release, as the manual search lists it.

    ``accepted`` is the profile's verdict and ``grabbable`` is the claim's: a
    release the profile refused is still a person's to choose, while one that
    never claimed this target is not.

        Attributes:
            accepted (bool):
            category (None | ReleaseCandidateResponseCategoryType0):
            format_score (int):
            grabbable (bool):
            id (str):
            indexer (str):
            indexer_name (str):
            info_url (None | str):
            languages (list[str]):
            matched_formats (list[str]):
            protocol (str):
            published (None | str):
            quality (None | str):
            reason (str):
            seeders (int | None):
            size (int | None):
            title (str):
            acquisition (None | str | Unset):
            blocklist_id (None | str | Unset):
    """

    accepted: bool
    category: None | ReleaseCandidateResponseCategoryType0
    format_score: int
    grabbable: bool
    id: str
    indexer: str
    indexer_name: str
    info_url: None | str
    languages: list[str]
    matched_formats: list[str]
    protocol: str
    published: None | str
    quality: None | str
    reason: str
    seeders: int | None
    size: int | None
    title: str
    acquisition: None | str | Unset = UNSET
    blocklist_id: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        accepted = self.accepted

        category: None | str
        if isinstance(self.category, str):
            category = self.category
        else:
            category = self.category

        format_score = self.format_score

        grabbable = self.grabbable

        id = self.id

        indexer = self.indexer

        indexer_name = self.indexer_name

        info_url: None | str
        info_url = self.info_url

        languages = self.languages

        matched_formats = self.matched_formats

        protocol = self.protocol

        published: None | str
        published = self.published

        quality: None | str
        quality = self.quality

        reason = self.reason

        seeders: int | None
        seeders = self.seeders

        size: int | None
        size = self.size

        title = self.title

        acquisition: None | str | Unset
        if isinstance(self.acquisition, Unset):
            acquisition = UNSET
        else:
            acquisition = self.acquisition

        blocklist_id: None | str | Unset
        if isinstance(self.blocklist_id, Unset):
            blocklist_id = UNSET
        else:
            blocklist_id = self.blocklist_id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "accepted": accepted,
                "category": category,
                "format_score": format_score,
                "grabbable": grabbable,
                "id": id,
                "indexer": indexer,
                "indexer_name": indexer_name,
                "info_url": info_url,
                "languages": languages,
                "matched_formats": matched_formats,
                "protocol": protocol,
                "published": published,
                "quality": quality,
                "reason": reason,
                "seeders": seeders,
                "size": size,
                "title": title,
            }
        )
        if acquisition is not UNSET:
            field_dict["acquisition"] = acquisition
        if blocklist_id is not UNSET:
            field_dict["blocklist_id"] = blocklist_id

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        accepted = d.pop("accepted")

        def _parse_category(
            data: object,
        ) -> None | ReleaseCandidateResponseCategoryType0:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                category_type_0 = check_release_candidate_response_category_type_0(data)

                return category_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | ReleaseCandidateResponseCategoryType0, data)

        category = _parse_category(d.pop("category"))

        format_score = d.pop("format_score")

        grabbable = d.pop("grabbable")

        id = d.pop("id")

        indexer = d.pop("indexer")

        indexer_name = d.pop("indexer_name")

        def _parse_info_url(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        info_url = _parse_info_url(d.pop("info_url"))

        languages = cast(list[str], d.pop("languages"))

        matched_formats = cast(list[str], d.pop("matched_formats"))

        protocol = d.pop("protocol")

        def _parse_published(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        published = _parse_published(d.pop("published"))

        def _parse_quality(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        quality = _parse_quality(d.pop("quality"))

        reason = d.pop("reason")

        def _parse_seeders(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        seeders = _parse_seeders(d.pop("seeders"))

        def _parse_size(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        size = _parse_size(d.pop("size"))

        title = d.pop("title")

        def _parse_acquisition(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        acquisition = _parse_acquisition(d.pop("acquisition", UNSET))

        def _parse_blocklist_id(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        blocklist_id = _parse_blocklist_id(d.pop("blocklist_id", UNSET))

        release_candidate_response = cls(
            accepted=accepted,
            category=category,
            format_score=format_score,
            grabbable=grabbable,
            id=id,
            indexer=indexer,
            indexer_name=indexer_name,
            info_url=info_url,
            languages=languages,
            matched_formats=matched_formats,
            protocol=protocol,
            published=published,
            quality=quality,
            reason=reason,
            seeders=seeders,
            size=size,
            title=title,
            acquisition=acquisition,
            blocklist_id=blocklist_id,
        )

        release_candidate_response.additional_properties = d
        return release_candidate_response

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
