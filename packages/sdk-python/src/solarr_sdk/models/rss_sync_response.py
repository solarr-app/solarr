from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RssSyncResponse")


@_attrs_define
class RssSyncResponse:
    """RSS sync of each indexer's recent releases (ADR-0057).

    ``last_started`` is null before the first pass; ``last_finished`` is null
    while a pass runs. ``next_due`` is null while RSS sync is off, and in the
    past when the next pass waits for the scheduler's next check.
    ``running`` is false on a host started without scheduled tasks.

        Attributes:
            enabled (bool):
            interval_minutes (int):
            last_finished (None | str):
            last_started (None | str):
            last_summary (str):
            next_due (None | str):
            running (bool):
    """

    enabled: bool
    interval_minutes: int
    last_finished: None | str
    last_started: None | str
    last_summary: str
    next_due: None | str
    running: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        enabled = self.enabled

        interval_minutes = self.interval_minutes

        last_finished: None | str
        last_finished = self.last_finished

        last_started: None | str
        last_started = self.last_started

        last_summary = self.last_summary

        next_due: None | str
        next_due = self.next_due

        running = self.running

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "enabled": enabled,
                "interval_minutes": interval_minutes,
                "last_finished": last_finished,
                "last_started": last_started,
                "last_summary": last_summary,
                "next_due": next_due,
                "running": running,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        enabled = d.pop("enabled")

        interval_minutes = d.pop("interval_minutes")

        def _parse_last_finished(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        last_finished = _parse_last_finished(d.pop("last_finished"))

        def _parse_last_started(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        last_started = _parse_last_started(d.pop("last_started"))

        last_summary = d.pop("last_summary")

        def _parse_next_due(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        next_due = _parse_next_due(d.pop("next_due"))

        running = d.pop("running")

        rss_sync_response = cls(
            enabled=enabled,
            interval_minutes=interval_minutes,
            last_finished=last_finished,
            last_started=last_started,
            last_summary=last_summary,
            next_due=next_due,
            running=running,
        )

        rss_sync_response.additional_properties = d
        return rss_sync_response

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
