from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.health_check_response_category import (
    HealthCheckResponseCategory,
    check_health_check_response_category,
)
from ..models.health_check_response_status import (
    HealthCheckResponseStatus,
    check_health_check_response_status,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="HealthCheckResponse")


@_attrs_define
class HealthCheckResponse:
    """One host, storage or provider component's latest observed state (ADR-0049).

    ``stale`` means the observation is older than the report's
    ``stale_after_seconds``; ``unknown`` means it was never observed. Neither is
    healthy. ``guidance`` is a stable recovery code the client words itself.

        Attributes:
            category (HealthCheckResponseCategory):
            checked_at (None | str):
            component (str):
            duration_ms (int | None):
            guidance (None | str):
            id (str):
            key (None | str):
            kind (None | str):
            message (str):
            stale (bool):
            status (HealthCheckResponseStatus):
    """

    category: HealthCheckResponseCategory
    checked_at: None | str
    component: str
    duration_ms: int | None
    guidance: None | str
    id: str
    key: None | str
    kind: None | str
    message: str
    stale: bool
    status: HealthCheckResponseStatus
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        category: str = self.category

        checked_at: None | str
        checked_at = self.checked_at

        component = self.component

        duration_ms: int | None
        duration_ms = self.duration_ms

        guidance: None | str
        guidance = self.guidance

        id = self.id

        key: None | str
        key = self.key

        kind: None | str
        kind = self.kind

        message = self.message

        stale = self.stale

        status: str = self.status

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "category": category,
                "checked_at": checked_at,
                "component": component,
                "duration_ms": duration_ms,
                "guidance": guidance,
                "id": id,
                "key": key,
                "kind": kind,
                "message": message,
                "stale": stale,
                "status": status,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        category = check_health_check_response_category(d.pop("category"))

        def _parse_checked_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        checked_at = _parse_checked_at(d.pop("checked_at"))

        component = d.pop("component")

        def _parse_duration_ms(data: object) -> int | None:
            if data is None:
                return data
            return cast(int | None, data)

        duration_ms = _parse_duration_ms(d.pop("duration_ms"))

        def _parse_guidance(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        guidance = _parse_guidance(d.pop("guidance"))

        id = d.pop("id")

        def _parse_key(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        key = _parse_key(d.pop("key"))

        def _parse_kind(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        kind = _parse_kind(d.pop("kind"))

        message = d.pop("message")

        stale = d.pop("stale")

        status = check_health_check_response_status(d.pop("status"))

        health_check_response = cls(
            category=category,
            checked_at=checked_at,
            component=component,
            duration_ms=duration_ms,
            guidance=guidance,
            id=id,
            key=key,
            kind=kind,
            message=message,
            stale=stale,
            status=status,
        )

        health_check_response.additional_properties = d
        return health_check_response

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
