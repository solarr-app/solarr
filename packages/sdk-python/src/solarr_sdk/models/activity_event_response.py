from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.activity_event_response_kind import (
    ActivityEventResponseKind,
    check_activity_event_response_kind,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="ActivityEventResponse")


@_attrs_define
class ActivityEventResponse:
    """One recent thing the host did, named for a reader.

    ``kind`` is ``grabbed``, ``imported``, ``failed`` (a download or import
    that failed; a search that found nothing is not one) or ``searching``.
    ``title`` is the title's name, or the release's once the title is gone, in
    which case ``owner`` and ``key`` are null: there is no page to link to.
    ``title`` is empty, and ``acquisition`` null, for a download removed from
    the queue since the event: nothing names it any more.
    ``items`` labels the items involved, and ``item_summary`` names them as one
    line; both are empty when it is the whole title.
    ``acquisition`` is the download the event belongs to, for a link to it;
    null for a search. ``message`` is a failure's reason, empty otherwise.

        Attributes:
            acquisition (None | str):
            at (str):
            id (str):
            item_summary (str):
            items (list[str]):
            key (None | str):
            kind (ActivityEventResponseKind):
            message (str):
            owner (None | str):
            title (str):
    """

    acquisition: None | str
    at: str
    id: str
    item_summary: str
    items: list[str]
    key: None | str
    kind: ActivityEventResponseKind
    message: str
    owner: None | str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        acquisition: None | str
        acquisition = self.acquisition

        at = self.at

        id = self.id

        item_summary = self.item_summary

        items = self.items

        key: None | str
        key = self.key

        kind: str = self.kind

        message = self.message

        owner: None | str
        owner = self.owner

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "at": at,
                "id": id,
                "item_summary": item_summary,
                "items": items,
                "key": key,
                "kind": kind,
                "message": message,
                "owner": owner,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_acquisition(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        acquisition = _parse_acquisition(d.pop("acquisition"))

        at = d.pop("at")

        id = d.pop("id")

        item_summary = d.pop("item_summary")

        items = cast(list[str], d.pop("items"))

        def _parse_key(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        key = _parse_key(d.pop("key"))

        kind = check_activity_event_response_kind(d.pop("kind"))

        message = d.pop("message")

        def _parse_owner(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        owner = _parse_owner(d.pop("owner"))

        title = d.pop("title")

        activity_event_response = cls(
            acquisition=acquisition,
            at=at,
            id=id,
            item_summary=item_summary,
            items=items,
            key=key,
            kind=kind,
            message=message,
            owner=owner,
            title=title,
        )

        activity_event_response.additional_properties = d
        return activity_event_response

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
