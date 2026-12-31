from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="RequestablePartItemResponse")


@_attrs_define
class RequestablePartItemResponse:
    """
    Attributes:
        air_date (datetime.date | None):
        code (str):
        has_image (bool):
        number (int):
        overview (str):
        runtime_minutes (int | None):
        title (str):
    """

    air_date: datetime.date | None
    code: str
    has_image: bool
    number: int
    overview: str
    runtime_minutes: int | None
    title: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        air_date: None | str
        if isinstance(self.air_date, datetime.date):
            air_date = self.air_date.isoformat()
        else:
            air_date = self.air_date

        code = self.code

        has_image = self.has_image

        number = self.number

        overview = self.overview

        runtime_minutes: int | None
        runtime_minutes = self.runtime_minutes

        title = self.title

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "air_date": air_date,
                "code": code,
                "has_image": has_image,
                "number": number,
                "overview": overview,
                "runtime_minutes": runtime_minutes,
                "title": title,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_air_date(data: object) -> datetime.date | None:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                air_date_type_0 = datetime.date.fromisoformat(data)

                return air_date_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(datetime.date | None, data)

        air_date = _parse_air_date(d.pop("air_date"))

        code = d.pop("code")

        has_image = d.pop("has_image")

        number = d.pop("number")

        overview = d.pop("overview")

        def _parse_runtime_minutes(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        runtime_minutes = _parse_runtime_minutes(d.pop("runtime_minutes"))

        title = d.pop("title")

        requestable_part_item_response = cls(
            air_date=air_date,
            code=code,
            has_image=has_image,
            number=number,
            overview=overview,
            runtime_minutes=runtime_minutes,
            title=title,
        )

        requestable_part_item_response.additional_properties = d
        return requestable_part_item_response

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
