from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.calendar_row_response_state import (
    CalendarRowResponseState,
    check_calendar_row_response_state,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="CalendarRowResponse")


@_attrs_define
class CalendarRowResponse:
    """One dated item, with the target it belongs to already resolved.

    Attributes:
        date (str):
        has_file (bool):
        item (None | str):
        key (str):
        kind (str):
        label (str):
        monitored (bool):
        name (None | str):
        owner (str):
        state (CalendarRowResponseState):
        target (str):
        title (str):
    """

    date: str
    has_file: bool
    item: None | str
    key: str
    kind: str
    label: str
    monitored: bool
    name: None | str
    owner: str
    state: CalendarRowResponseState
    target: str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        date = self.date

        has_file = self.has_file

        item: None | str
        item = self.item

        key = self.key

        kind = self.kind

        label = self.label

        monitored = self.monitored

        name: None | str
        name = self.name

        owner = self.owner

        state: str = self.state

        target = self.target

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "date": date,
                "has_file": has_file,
                "item": item,
                "key": key,
                "kind": kind,
                "label": label,
                "monitored": monitored,
                "name": name,
                "owner": owner,
                "state": state,
                "target": target,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        date = d.pop("date")

        has_file = d.pop("has_file")

        def _parse_item(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        item = _parse_item(d.pop("item"))

        key = d.pop("key")

        kind = d.pop("kind")

        label = d.pop("label")

        monitored = d.pop("monitored")

        def _parse_name(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        name = _parse_name(d.pop("name"))

        owner = d.pop("owner")

        state = check_calendar_row_response_state(d.pop("state"))

        target = d.pop("target")

        title = d.pop("title")

        calendar_row_response = cls(
            date=date,
            has_file=has_file,
            item=item,
            key=key,
            kind=kind,
            label=label,
            monitored=monitored,
            name=name,
            owner=owner,
            state=state,
            target=target,
            title=title,
        )

        calendar_row_response.additional_properties = d
        return calendar_row_response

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
