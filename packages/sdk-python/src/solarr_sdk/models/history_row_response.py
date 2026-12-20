from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="HistoryRowResponse")


@_attrs_define
class HistoryRowResponse:
    """One recorded transition, joined to the acquisition it happened to.

    ``removed`` says the acquisition is no longer in the queue, so it can be
    neither opened nor blocked. What it was about stays on the row; ``target``,
    ``owner`` and ``key`` are null together only for one removed before the
    host kept that, which is a fact rather than an error.

    ``recorded`` reasons the same way about time. It is the UTC instant the
    host wrote the step down, and it is null for a row written before the host
    recorded one — rows that predate the column, which no migration can date
    afterwards. A blank there says the time is unknown, which is a fact too;
    filling it in would say the step happened at a moment nobody measured.

        Attributes:
            acquisition (str):
            item_summary (str):
            items (list[str]):
            key (None | str):
            message (str):
            owner (None | str):
            position (int):
            quality (None | str):
            recorded (None | str):
            release_title (None | str):
            removed (bool):
            state (str):
            target (None | str):
            title (str):
    """

    acquisition: str
    item_summary: str
    items: list[str]
    key: None | str
    message: str
    owner: None | str
    position: int
    quality: None | str
    recorded: None | str
    release_title: None | str
    removed: bool
    state: str
    target: None | str
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        acquisition = self.acquisition

        item_summary = self.item_summary

        items = self.items

        key: None | str
        key = self.key

        message = self.message

        owner: None | str
        owner = self.owner

        position = self.position

        quality: None | str
        quality = self.quality

        recorded: None | str
        recorded = self.recorded

        release_title: None | str
        release_title = self.release_title

        removed = self.removed

        state = self.state

        target: None | str
        target = self.target

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "acquisition": acquisition,
                "item_summary": item_summary,
                "items": items,
                "key": key,
                "message": message,
                "owner": owner,
                "position": position,
                "quality": quality,
                "recorded": recorded,
                "release_title": release_title,
                "removed": removed,
                "state": state,
                "target": target,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        acquisition = d.pop("acquisition")

        item_summary = d.pop("item_summary")

        items = cast(list[str], d.pop("items"))

        def _parse_key(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        key = _parse_key(d.pop("key"))

        message = d.pop("message")

        def _parse_owner(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        owner = _parse_owner(d.pop("owner"))

        position = d.pop("position")

        def _parse_quality(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        quality = _parse_quality(d.pop("quality"))

        def _parse_recorded(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        recorded = _parse_recorded(d.pop("recorded"))

        def _parse_release_title(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        release_title = _parse_release_title(d.pop("release_title"))

        removed = d.pop("removed")

        state = d.pop("state")

        def _parse_target(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        target = _parse_target(d.pop("target"))

        title = d.pop("title")

        history_row_response = cls(
            acquisition=acquisition,
            item_summary=item_summary,
            items=items,
            key=key,
            message=message,
            owner=owner,
            position=position,
            quality=quality,
            recorded=recorded,
            release_title=release_title,
            removed=removed,
            state=state,
            target=target,
            title=title,
        )

        history_row_response.additional_properties = d
        return history_row_response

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
