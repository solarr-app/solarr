from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="TargetNumberingResponse")


@_attrs_define
class TargetNumberingResponse:
    """How a target's items are numbered in release and file names (ADR-0098).

    ``current`` is one of ``choices``, the owning module's vocabulary: for a
    series, ``standard``, ``daily`` and ``anime``. ``suggested`` is the choice
    its metadata speaks for where that is another one, else null.

        Attributes:
            choices (list[str]):
            current (str):
            suggested (None | str):
    """

    choices: list[str]
    current: str
    suggested: None | str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        choices = self.choices

        current = self.current

        suggested: None | str
        suggested = self.suggested

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "choices": choices,
                "current": current,
                "suggested": suggested,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        choices = cast(list[str], d.pop("choices"))

        current = d.pop("current")

        def _parse_suggested(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        suggested = _parse_suggested(d.pop("suggested"))

        target_numbering_response = cls(
            choices=choices,
            current=current,
            suggested=suggested,
        )

        target_numbering_response.additional_properties = d
        return target_numbering_response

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
