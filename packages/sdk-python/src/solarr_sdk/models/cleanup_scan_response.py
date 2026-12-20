from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.cleanup_scan_response_state import (
    CleanupScanResponseState,
    check_cleanup_scan_response_state,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="CleanupScanResponse")


@_attrs_define
class CleanupScanResponse:
    """
    Attributes:
        age_days (int):
        completed (None | str):
        created (str):
        expires_at (None | str):
        id (str):
        instance_key (str):
        job_id (int):
        message (str):
        row_count (int):
        state (CleanupScanResponseState):
        user_count (int):
    """

    age_days: int
    completed: None | str
    created: str
    expires_at: None | str
    id: str
    instance_key: str
    job_id: int
    message: str
    row_count: int
    state: CleanupScanResponseState
    user_count: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        age_days = self.age_days

        completed: None | str
        completed = self.completed

        created = self.created

        expires_at: None | str
        expires_at = self.expires_at

        id = self.id

        instance_key = self.instance_key

        job_id = self.job_id

        message = self.message

        row_count = self.row_count

        state: str = self.state

        user_count = self.user_count

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "age_days": age_days,
                "completed": completed,
                "created": created,
                "expires_at": expires_at,
                "id": id,
                "instance_key": instance_key,
                "job_id": job_id,
                "message": message,
                "row_count": row_count,
                "state": state,
                "user_count": user_count,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        age_days = d.pop("age_days")

        def _parse_completed(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        completed = _parse_completed(d.pop("completed"))

        created = d.pop("created")

        def _parse_expires_at(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        expires_at = _parse_expires_at(d.pop("expires_at"))

        id = d.pop("id")

        instance_key = d.pop("instance_key")

        job_id = d.pop("job_id")

        message = d.pop("message")

        row_count = d.pop("row_count")

        state = check_cleanup_scan_response_state(d.pop("state"))

        user_count = d.pop("user_count")

        cleanup_scan_response = cls(
            age_days=age_days,
            completed=completed,
            created=created,
            expires_at=expires_at,
            id=id,
            instance_key=instance_key,
            job_id=job_id,
            message=message,
            row_count=row_count,
            state=state,
            user_count=user_count,
        )

        cleanup_scan_response.additional_properties = d
        return cleanup_scan_response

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
