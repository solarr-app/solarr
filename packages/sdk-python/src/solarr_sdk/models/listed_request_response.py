from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.listed_request_response_cover_aspect import (
    ListedRequestResponseCoverAspect,
    check_listed_request_response_cover_aspect,
)
from ..models.listed_request_response_status import (
    ListedRequestResponseStatus,
    check_listed_request_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ListedRequestResponse")


@_attrs_define
class ListedRequestResponse:
    """A request as an admin reads it.

    Attributes:
        expected (datetime.date | None):
        files (int):
        has_poster (bool):
        id (int):
        items (int):
        key (None | str):
        kind (str):
        namespace (str):
        overview (str):
        owner (None | str):
        part (None | str):
        part_label (None | str):
        requested_at (datetime.datetime):
        so_far (bool):
        status (ListedRequestResponseStatus):
        title (str):
        username (str):
        value (str):
        year (int | None):
        cover_aspect (ListedRequestResponseCoverAspect | Unset):  Default: 'poster'.
        progress (float | None | Unset):
    """

    expected: datetime.date | None
    files: int
    has_poster: bool
    id: int
    items: int
    key: None | str
    kind: str
    namespace: str
    overview: str
    owner: None | str
    part: None | str
    part_label: None | str
    requested_at: datetime.datetime
    so_far: bool
    status: ListedRequestResponseStatus
    title: str
    username: str
    value: str
    year: int | None
    cover_aspect: ListedRequestResponseCoverAspect | Unset = "poster"
    progress: float | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        expected: None | str
        if isinstance(self.expected, datetime.date):
            expected = self.expected.isoformat()
        else:
            expected = self.expected

        files = self.files

        has_poster = self.has_poster

        id = self.id

        items = self.items

        key: None | str
        key = self.key

        kind = self.kind

        namespace = self.namespace

        overview = self.overview

        owner: None | str
        owner = self.owner

        part: None | str
        part = self.part

        part_label: None | str
        part_label = self.part_label

        requested_at = self.requested_at.isoformat()

        so_far = self.so_far

        status: str = self.status

        title = self.title

        username = self.username

        value = self.value

        year: int | None
        year = self.year

        cover_aspect: str | Unset = UNSET
        if not isinstance(self.cover_aspect, Unset):
            cover_aspect = self.cover_aspect

        progress: float | None | Unset
        if isinstance(self.progress, Unset):
            progress = UNSET
        else:
            progress = self.progress

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "expected": expected,
                "files": files,
                "has_poster": has_poster,
                "id": id,
                "items": items,
                "key": key,
                "kind": kind,
                "namespace": namespace,
                "overview": overview,
                "owner": owner,
                "part": part,
                "part_label": part_label,
                "requested_at": requested_at,
                "so_far": so_far,
                "status": status,
                "title": title,
                "username": username,
                "value": value,
                "year": year,
            }
        )
        if cover_aspect is not UNSET:
            field_dict["cover_aspect"] = cover_aspect
        if progress is not UNSET:
            field_dict["progress"] = progress

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_expected(data: object) -> datetime.date | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                expected_type_0 = datetime.date.fromisoformat(data)

                return expected_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.date | None, data)

        expected = _parse_expected(d.pop("expected"))

        files = d.pop("files")

        has_poster = d.pop("has_poster")

        id = d.pop("id")

        items = d.pop("items")

        def _parse_key(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        key = _parse_key(d.pop("key"))

        kind = d.pop("kind")

        namespace = d.pop("namespace")

        overview = d.pop("overview")

        def _parse_owner(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        owner = _parse_owner(d.pop("owner"))

        def _parse_part(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        part = _parse_part(d.pop("part"))

        def _parse_part_label(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        part_label = _parse_part_label(d.pop("part_label"))

        requested_at = datetime.datetime.fromisoformat(d.pop("requested_at"))

        so_far = d.pop("so_far")

        status = check_listed_request_response_status(d.pop("status"))

        title = d.pop("title")

        username = d.pop("username")

        value = d.pop("value")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        _cover_aspect = d.pop("cover_aspect", UNSET)
        cover_aspect: ListedRequestResponseCoverAspect | Unset
        if isinstance(_cover_aspect, Unset):
            cover_aspect = UNSET
        else:
            cover_aspect = check_listed_request_response_cover_aspect(_cover_aspect)

        def _parse_progress(data: object) -> float | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(float | None | Unset, data)

        progress = _parse_progress(d.pop("progress", UNSET))

        listed_request_response = cls(
            expected=expected,
            files=files,
            has_poster=has_poster,
            id=id,
            items=items,
            key=key,
            kind=kind,
            namespace=namespace,
            overview=overview,
            owner=owner,
            part=part,
            part_label=part_label,
            requested_at=requested_at,
            so_far=so_far,
            status=status,
            title=title,
            username=username,
            value=value,
            year=year,
            cover_aspect=cover_aspect,
            progress=progress,
        )

        listed_request_response.additional_properties = d
        return listed_request_response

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
