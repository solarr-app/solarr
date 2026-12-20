from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="HealthRunResponse")


@_attrs_define
class HealthRunResponse:
    """The latest health-check job, queued, running or finished.

    Attributes:
        created (str):
        ended (None | str):
        id (str):
        message (str):
        started (None | str):
        state (str):
    """

    created: str
    ended: None | str
    id: str
    message: str
    started: None | str
    state: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        created = self.created

        ended: None | str
        ended = self.ended

        id = self.id

        message = self.message

        started: None | str
        started = self.started

        state = self.state

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "created": created,
                "ended": ended,
                "id": id,
                "message": message,
                "started": started,
                "state": state,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        created = d.pop("created")

        def _parse_ended(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        ended = _parse_ended(d.pop("ended"))

        id = d.pop("id")

        message = d.pop("message")

        def _parse_started(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        started = _parse_started(d.pop("started"))

        state = d.pop("state")

        health_run_response = cls(
            created=created,
            ended=ended,
            id=id,
            message=message,
            started=started,
            state=state,
        )

        health_run_response.additional_properties = d
        return health_run_response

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
