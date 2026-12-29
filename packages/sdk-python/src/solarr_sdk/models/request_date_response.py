from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestDateResponse")


@_attrs_define
class RequestDateResponse:
    """
    Attributes:
        available (bool):
        date (datetime.date):
        kind (str):
        label (None | str):
        namespace (str):
        part (None | str):
        part_label (None | str):
        title (str):
        value (str):
        year (int | None):
    """

    available: bool
    date: datetime.date
    kind: str
    label: None | str
    namespace: str
    part: None | str
    part_label: None | str
    title: str
    value: str
    year: int | None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        available = self.available

        date = self.date.isoformat()

        kind = self.kind

        label: None | str
        label = self.label

        namespace = self.namespace

        part: None | str
        part = self.part

        part_label: None | str
        part_label = self.part_label

        title = self.title

        value = self.value

        year: int | None
        year = self.year

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "available": available,
                "date": date,
                "kind": kind,
                "label": label,
                "namespace": namespace,
                "part": part,
                "part_label": part_label,
                "title": title,
                "value": value,
                "year": year,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        available = d.pop("available")

        date = datetime.date.fromisoformat(d.pop("date"))

        kind = d.pop("kind")

        def _parse_label(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        label = _parse_label(d.pop("label"))

        namespace = d.pop("namespace")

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

        title = d.pop("title")

        value = d.pop("value")

        def _parse_year(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        year = _parse_year(d.pop("year"))

        request_date_response = cls(
            available=available,
            date=date,
            kind=kind,
            label=label,
            namespace=namespace,
            part=part,
            part_label=part_label,
            title=title,
            value=value,
            year=year,
        )

        request_date_response.additional_properties = d
        return request_date_response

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
