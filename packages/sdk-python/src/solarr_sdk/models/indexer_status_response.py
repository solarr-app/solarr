from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="IndexerStatusResponse")


@_attrs_define
class IndexerStatusResponse:
    """One indexer's failure back-off (ADR-0059).

    ``disabled_until`` stays set after the period passes, until the indexer
    next answers; ``disabled`` is whether it is skipped now.

        Attributes:
            disabled (bool):
            disabled_until (None | str):
            escalation_level (int):
            initial_failure (None | str):
            key (str):
            most_recent_failure (None | str):
            name (str):
    """

    disabled: bool
    disabled_until: None | str
    escalation_level: int
    initial_failure: None | str
    key: str
    most_recent_failure: None | str
    name: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        disabled = self.disabled

        disabled_until: None | str
        disabled_until = self.disabled_until

        escalation_level = self.escalation_level

        initial_failure: None | str
        initial_failure = self.initial_failure

        key = self.key

        most_recent_failure: None | str
        most_recent_failure = self.most_recent_failure

        name = self.name

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "disabled": disabled,
                "disabled_until": disabled_until,
                "escalation_level": escalation_level,
                "initial_failure": initial_failure,
                "key": key,
                "most_recent_failure": most_recent_failure,
                "name": name,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        disabled = d.pop("disabled")

        def _parse_disabled_until(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        disabled_until = _parse_disabled_until(d.pop("disabled_until"))

        escalation_level = d.pop("escalation_level")

        def _parse_initial_failure(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        initial_failure = _parse_initial_failure(d.pop("initial_failure"))

        key = d.pop("key")

        def _parse_most_recent_failure(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        most_recent_failure = _parse_most_recent_failure(d.pop("most_recent_failure"))

        name = d.pop("name")

        indexer_status_response = cls(
            disabled=disabled,
            disabled_until=disabled_until,
            escalation_level=escalation_level,
            initial_failure=initial_failure,
            key=key,
            most_recent_failure=most_recent_failure,
            name=name,
        )

        indexer_status_response.additional_properties = d
        return indexer_status_response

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
