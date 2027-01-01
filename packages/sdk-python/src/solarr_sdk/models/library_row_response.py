from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.target_details_response import TargetDetailsResponse


T = TypeVar("T", bound="LibraryRowResponse")


@_attrs_define
class LibraryRowResponse:
    """One combined-library row: identity, kind, monitoring and its counts.

    ``kind`` is the media type's own presentation word, so a client facets on
    what the host said rather than on a list it hard-codes.

        Attributes:
            author (None | str):
            details (None | TargetDetailsResponse):
            file_count (int):
            item_count (int):
            key (str):
            kind (str):
            last_aired (None | str):
            missing_count (int):
            monitored (bool):
            narrator (None | str):
            network (None | str):
            owner (str):
            poster (bool):
            quality_profile (str):
            rating (float | None):
            release (None | str):
            runtime_minutes (int | None):
            size_on_disk (int):
            sort_title (str):
            status (None | str):
            tag_ids (list[int]):
            target (str):
            title (str):
            year (int | None):
    """

    author: None | str
    details: None | TargetDetailsResponse
    file_count: int
    item_count: int
    key: str
    kind: str
    last_aired: None | str
    missing_count: int
    monitored: bool
    narrator: None | str
    network: None | str
    owner: str
    poster: bool
    quality_profile: str
    rating: float | None
    release: None | str
    runtime_minutes: int | None
    size_on_disk: int
    sort_title: str
    status: None | str
    tag_ids: list[int]
    target: str
    title: str
    year: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.target_details_response import TargetDetailsResponse  # noqa: PLC0415

        author: None | str
        author = self.author

        details: dict[str, Any] | None
        if isinstance(self.details, TargetDetailsResponse):
            details = self.details.to_dict()
        else:
            details = self.details

        file_count = self.file_count

        item_count = self.item_count

        key = self.key

        kind = self.kind

        last_aired: None | str
        last_aired = self.last_aired

        missing_count = self.missing_count

        monitored = self.monitored

        narrator: None | str
        narrator = self.narrator

        network: None | str
        network = self.network

        owner = self.owner

        poster = self.poster

        quality_profile = self.quality_profile

        rating: float | None
        rating = self.rating

        release: None | str
        release = self.release

        runtime_minutes: int | None
        runtime_minutes = self.runtime_minutes

        size_on_disk = self.size_on_disk

        sort_title = self.sort_title

        status: None | str
        status = self.status

        tag_ids = self.tag_ids

        target = self.target

        title = self.title

        year: int | None
        year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "author": author,
                "details": details,
                "file_count": file_count,
                "item_count": item_count,
                "key": key,
                "kind": kind,
                "last_aired": last_aired,
                "missing_count": missing_count,
                "monitored": monitored,
                "narrator": narrator,
                "network": network,
                "owner": owner,
                "poster": poster,
                "quality_profile": quality_profile,
                "rating": rating,
                "release": release,
                "runtime_minutes": runtime_minutes,
                "size_on_disk": size_on_disk,
                "sort_title": sort_title,
                "status": status,
                "tag_ids": tag_ids,
                "target": target,
                "title": title,
                "year": year,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.target_details_response import TargetDetailsResponse  # noqa: PLC0415

        d = dict(src_dict)

        def _parse_author(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        author = _parse_author(d.pop("author"))

        def _parse_details(data: object) -> None | TargetDetailsResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                details_type_0 = TargetDetailsResponse.from_dict(data)

                return details_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | TargetDetailsResponse, data)

        details = _parse_details(d.pop("details"))

        file_count = d.pop("file_count")

        item_count = d.pop("item_count")

        key = d.pop("key")

        kind = d.pop("kind")

        def _parse_last_aired(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        last_aired = _parse_last_aired(d.pop("last_aired"))

        missing_count = d.pop("missing_count")

        monitored = d.pop("monitored")

        def _parse_narrator(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        narrator = _parse_narrator(d.pop("narrator"))

        def _parse_network(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        network = _parse_network(d.pop("network"))

        owner = d.pop("owner")

        poster = d.pop("poster")

        quality_profile = d.pop("quality_profile")

        def _parse_rating(data: object) -> float | None:
            if data is None:
                return data
            return cast(float | None, data)

        rating = _parse_rating(d.pop("rating"))

        def _parse_release(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        release = _parse_release(d.pop("release"))

        def _parse_runtime_minutes(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        runtime_minutes = _parse_runtime_minutes(d.pop("runtime_minutes"))

        size_on_disk = d.pop("size_on_disk")

        sort_title = d.pop("sort_title")

        def _parse_status(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        status = _parse_status(d.pop("status"))

        tag_ids = cast(list[int], d.pop("tag_ids"))

        target = d.pop("target")

        title = d.pop("title")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        library_row_response = cls(
            author=author,
            details=details,
            file_count=file_count,
            item_count=item_count,
            key=key,
            kind=kind,
            last_aired=last_aired,
            missing_count=missing_count,
            monitored=monitored,
            narrator=narrator,
            network=network,
            owner=owner,
            poster=poster,
            quality_profile=quality_profile,
            rating=rating,
            release=release,
            runtime_minutes=runtime_minutes,
            size_on_disk=size_on_disk,
            sort_title=sort_title,
            status=status,
            tag_ids=tag_ids,
            target=target,
            title=title,
            year=year,
        )

        library_row_response.additional_properties = d
        return library_row_response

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
