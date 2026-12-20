from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.activity_event_response import ActivityEventResponse


T = TypeVar("T", bound="ActivityResponse")


@_attrs_define
class ActivityResponse:
    """The recent-activity read: events since a cursor.

    What is running now is not here: the queue and the search operations list
    answer that (``GET /api/v1/search-operations`` without ``target``).

    Pass ``cursor`` back as ``since`` to get only what happened after this
    answer, none missed and none twice. ``more`` says a source stopped at the
    limit (each source, grabs-and-imports and searches, answers at most
    ``limit`` events): ask again with the new cursor at once. Without ``since`` the
    answer is the latest events and the current cursor, so a reader starts
    from now and never mistakes earlier history for news.

        Attributes:
            cursor (str):
            events (list[ActivityEventResponse]):
            more (bool):
    """

    cursor: str
    events: list[ActivityEventResponse]
    more: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.activity_event_response import ActivityEventResponse  # noqa: PLC0415

        cursor = self.cursor

        events = []
        for events_item_data in self.events:
            events_item = events_item_data.to_dict()
            events.append(events_item)

        more = self.more

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "cursor": cursor,
                "events": events,
                "more": more,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.activity_event_response import ActivityEventResponse  # noqa: PLC0415

        d = dict(src_dict)
        cursor = d.pop("cursor")

        events = []
        _events = d.pop("events")
        for events_item_data in _events:
            events_item = ActivityEventResponse.from_dict(events_item_data)

            events.append(events_item)

        more = d.pop("more")

        activity_response = cls(
            cursor=cursor,
            events=events,
            more=more,
        )

        activity_response.additional_properties = d
        return activity_response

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
