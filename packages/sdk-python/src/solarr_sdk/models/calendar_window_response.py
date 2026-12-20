from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.calendar_row_response import CalendarRowResponse


T = TypeVar("T", bound="CalendarWindowResponse")


@_attrs_define
class CalendarWindowResponse:
    """An inclusive date window and everything dated inside it, earliest first.

    Attributes:
        end (str):
        entries (list[CalendarRowResponse]):
        start (str):
    """

    end: str
    entries: list[CalendarRowResponse]
    start: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.calendar_row_response import CalendarRowResponse  # noqa: PLC0415

        end = self.end

        entries = []
        for entries_item_data in self.entries:
            entries_item = entries_item_data.to_dict()
            entries.append(entries_item)

        start = self.start

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "end": end,
                "entries": entries,
                "start": start,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.calendar_row_response import CalendarRowResponse  # noqa: PLC0415

        d = dict(src_dict)
        end = d.pop("end")

        entries = []
        _entries = d.pop("entries")
        for entries_item_data in _entries:
            entries_item = CalendarRowResponse.from_dict(entries_item_data)

            entries.append(entries_item)

        start = d.pop("start")

        calendar_window_response = cls(
            end=end,
            entries=entries,
            start=start,
        )

        calendar_window_response.additional_properties = d
        return calendar_window_response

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
